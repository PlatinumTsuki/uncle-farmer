/* bootstrap.exe: Uncle Farmer's updater/bootstrapper. Imports only Windows system DLLs, never the
 * application's Python runtime, so a half-replaced UncleFarmer.exe cannot stop it.
 *
 *   bootstrap.exe [args]
 *       recover an interrupted update if one is pending, then start UncleFarmer.exe [args] and exit
 *   bootstrap.exe --relaunch <pid>
 *       wait until that process has ended (the update copier, or an app that found an unfinished
 *       update), then the same: recover if needed, start UncleFarmer.exe, exit
 *   bootstrap.exe --update <copier> <pid> <version> <token>
 *       the app's update: run the staged copier (update\new\...\UncleFarmer.exe --apply-update),
 *       which waits for the old app <pid> to close and replaces the files. When it exits 0, recover
 *       if needed, start the updated UncleFarmer.exe and exit. RESTART_WITHHELD: start nothing
 *       (the old app still runs, or a rollback was incomplete; the copier has said so). Any other
 *       end (killed, crashed, never started): note it for the app, then, once <pid> has ended,
 *       recover and start as above; while <pid> still runs, start nothing.
 *   --relaunch or --update with another number of arguments is refused: nothing is started.
 *
 * Recovering is running the rescue copy, .recovery\runtime\UncleFarmer.exe. When it runs and fails,
 * the app is not started. When it cannot be started at all (missing, locked, not allowed), the app is
 * started with --recovered: it reads the journal itself, closes one that never touched the
 * installation, and otherwise stops and says so if the update is unfinished.
 *
 * It has no console: what it cannot do is shown in a message box, in English and in French (it has
 * no access to the application's translations), and noted in .recovery for the app to tell too.
 * UF_BOOTSTRAP_MESSAGE_FILE, when set, names a file that gets the box's text (UTF-16) instead of a
 * box being opened: for the tests, which must never wait for someone to close one.
 *
 * While it waits long for the copier or the rescue runtime, neither of which has a window or makes a
 * sound, it beeps softly so a player who cannot see knows that work goes on; not while the program
 * waited for shows a window (the copier's box after a failed rollback). UF_BOOTSTRAP_BEEP_FILE, when
 * set, names a file that gets a line per beep instead of a sound, and UF_BOOTSTRAP_BEEP_MS
 * ("after,every", milliseconds) then shortens the waits: for the tests.
 *
 * Ordinary updates never replace this file: updater.BOOTSTRAP is protected, and only a missing or
 * older bootstrap is put in place after a committed update. The copier does that by renaming this
 * file while it may still be running, so nothing here may depend on its own name after it started. */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <mmsystem.h>
#include <math.h>
#include <wchar.h>
#include <wctype.h>
#include <stdio.h>
#include <stdlib.h>

#define CAP 32768
#define APP L"UncleFarmer.exe"
#define WAIT_MS 120000
/* How long a failed copier's old app gets to end (it may just be closing). Under
 * updater.READY_SECONDS: an app still open learns of the failure before it gives up on its own. */
#define OLD_APP_MS 10000
/* The beeps: the first after this much waiting (counted over the copier and the rescue runtime
 * together), then one this often. */
#define BEEP_AFTER_MS 10000
#define BEEP_EVERY_MS 5000
#define BEEP_HZ 880
#define BEEP_LENGTH_MS 250
#define BEEP_RATE 22050      /* samples a second, mono, 16 bits */
#define BEEP_SAMPLES (BEEP_RATE * BEEP_LENGTH_MS / 1000)
#define BEEP_VOLUME 9000     /* of 32767 */
#define RESTART_WITHHELD 3      /* updater.RESTART_WITHHELD: the copier's "do not start the app" */
/* updater.BOOTSTRAP_MARKER, the protocol (the arguments and exit codes above): without it, the
 * application takes this file for a missing bootstrap. A change of protocol needs a new one. */
__attribute__((used)) static const char bootstrap_marker[] = "UNCLEFARMER-BOOTSTRAP-2";
/* updater.BOOTSTRAP_REVISION: raised with every change of this program that players must get; an
 * update puts a newer revision in place of an older one. */
__attribute__((used)) static const char bootstrap_revision[] = "UNCLEFARMER-BOOTSTRAP-REV-3";
static wchar_t root[CAP], path[CAP], command[CAP * 2];

/* No link or junction on the installation folder (root) or anywhere below it on the way to value.
 * What lies above root is the player's own business, as for update_recovery.safe(). A value outside
 * root is checked from the drive letter. */
static int safe_path(const wchar_t *value) {
    wchar_t buffer[CAP];
    if (wcslen(value) >= CAP || wcslen(value) < 3) return 0;
    wcscpy(buffer, value);
    const wchar_t *slash = wcsrchr(root, L'\\');
    size_t above = slash ? (size_t)(slash - root) : 0;       /* the length of root's parent folder */
    size_t length = wcslen(root);
    if (_wcsnicmp(value, root, length) != 0 || (value[length] != L'\\' && value[length] != 0)) above = 0;
    for (wchar_t *p = buffer + 3; ; ++p) {
        if (*p == L'\\' || *p == 0) {
            wchar_t saved = *p;
            if ((size_t)(p - buffer) > above) {
                *p = 0;
                DWORD attr = GetFileAttributesW(buffer);
                *p = saved;
                if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_REPARSE_POINT)) return 0;
            }
            if (saved == 0) break;
        }
    }
    return 1;
}

/* Write text into .recovery\name (CREATE_NEW or CREATE_ALWAYS), unless that would go through a
 * link or the folder cannot be written. */
static void record(const wchar_t *name, DWORD disposition, const char *text, int length) {
    static wchar_t log[CAP], folder[CAP];
    swprintf(log, CAP, L"%ls\\.recovery\\%ls", root, name);
    if (!root[0] || !safe_path(log)) return;
    swprintf(folder, CAP, L"%ls\\.recovery", root);
    CreateDirectoryW(folder, NULL);
    HANDLE file = CreateFileW(log, GENERIC_WRITE, FILE_SHARE_READ, NULL, disposition,
                              FILE_ATTRIBUTE_NORMAL | FILE_FLAG_WRITE_THROUGH, NULL);
    if (file == INVALID_HANDLE_VALUE) return;
    DWORD written;
    WriteFile(file, text, (DWORD)length, &written, NULL);
    FlushFileBuffers(file);
    CloseHandle(file);
}

/* Tell the person: a screen reader reads the box out. */
static void show(const wchar_t *text) {
    static wchar_t hook[CAP];
    DWORD n = GetEnvironmentVariableW(L"UF_BOOTSTRAP_MESSAGE_FILE", hook, CAP);
    if (n && n < CAP) {
        HANDLE file = CreateFileW(hook, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS,
                                  FILE_ATTRIBUTE_NORMAL, NULL);
        if (file == INVALID_HANDLE_VALUE) return;
        DWORD written;
        WriteFile(file, text, (DWORD)(wcslen(text) * sizeof(wchar_t)), &written, NULL);
        CloseHandle(file);
        return;
    }
    MessageBoxW(NULL, text, L"Uncle Farmer", MB_OK | MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST);
}

/* A .recovery note the app reads out at its next start (updater.BOOTSTRAP_ERROR). */
static void error_note(const char *text, int length) {
    static unsigned long long last;
    wchar_t name[64];
    unsigned long long tick = GetTickCount64();
    if (tick <= last) tick = last + 1;          /* two notes within one tick keep their own files */
    last = tick;
    swprintf(name, 64, L"bootstrap-error-%lu-%llu.txt", (unsigned long)GetCurrentProcessId(), tick);
    record(name, CREATE_NEW, text, length);
}

/* What failed (without a final period), in English and in French. updating: the request was an
 * update, so the app that asked for it may well still be open. */
static void failure(const wchar_t *english, const wchar_t *french, DWORD code, int updating) {
    static wchar_t message[CAP * 2 + 2048];
    char text[512];
    int length = snprintf(text, sizeof(text), "%ls (Windows/process code %lu). %s\r\n", english, (unsigned long)code,
                          updating ? "The update was not applied." : "Uncle Farmer was not started.");
    /* the note first: it stays if the box is closed by force */
    if (length > 0 && length < (int)sizeof(text)) error_note(text, length);
    int known = root[0] != 0;
    if (swprintf(message, CAP * 2 + 2048,
                 L"%ls.\r\n%ls\r\n%ls%ls%lsCode: %lu\r\n"
                 L"The files in the .recovery folder are kept: do not delete them.\r\n\r\n"
                 L"%ls.\r\n%ls\r\n%ls%ls%lsCode : %lu\r\n"
                 L"Les fichiers du dossier .recovery sont conserv\u00e9s : ne les supprimez pas.",
                 english, updating ? L"The update was not applied." : L"Uncle Farmer was not started.",
                 known ? L"Folder: " : L"", root, known ? L"\r\n" : L"", (unsigned long)code,
                 french, updating ? L"La mise \u00e0 jour n'a pas \u00e9t\u00e9 appliqu\u00e9e."
                                  : L"Uncle Farmer n'a pas \u00e9t\u00e9 lanc\u00e9.",
                 known ? L"Dossier : " : L"", root, known ? L"\r\n" : L"", (unsigned long)code) < 0)
        return;
    show(message);
}

static DWORD beep_left = BEEP_AFTER_MS, beep_every = BEEP_EVERY_MS;
static wchar_t beep_hook[CAP];

static void beep_setup(void) {
    DWORD n = GetEnvironmentVariableW(L"UF_BOOTSTRAP_BEEP_FILE", beep_hook, CAP);
    if (!n || n >= CAP) {
        beep_hook[0] = 0;
        return;
    }
    wchar_t times[64];
    n = GetEnvironmentVariableW(L"UF_BOOTSTRAP_BEEP_MS", times, 64);
    if (!n || n >= 64) return;
    wchar_t *rest;
    unsigned long after = wcstoul(times, &rest, 10);
    unsigned long every = *rest == L',' ? wcstoul(rest + 1, NULL, 10) : 0;
    if (after && every) {
        beep_left = after;
        beep_every = every;
    }
}

/* The tone as a WAV file in memory, played as any program's sound: Beep() goes where Windows puts its
 * system beeps, which is silent on some computers. */
static void play_tone(void) {
    static struct {
        char riff[4]; DWORD size; char wave[8]; DWORD format_size; WORD format, channels;
        DWORD rate, bytes_a_second; WORD block, bits; char data[4]; DWORD data_size; short samples[BEEP_SAMPLES];
    } tone = {{'R', 'I', 'F', 'F'}, 36 + 2 * BEEP_SAMPLES, {'W', 'A', 'V', 'E', 'f', 'm', 't', ' '}, 16, 1, 1,
              BEEP_RATE, 2 * BEEP_RATE, 2, 16, {'d', 'a', 't', 'a'}, 2 * BEEP_SAMPLES, {0}};
    for (int i = 0; i < BEEP_SAMPLES; i++) {
        int edge = i < BEEP_SAMPLES - i ? i : BEEP_SAMPLES - i;    /* faded at both ends: no click */
        double fade = edge < 200 ? edge / 200.0 : 1.0;
        tone.samples[i] = (short)(BEEP_VOLUME * fade * sin(6.283185307179586 * BEEP_HZ * i / BEEP_RATE));
    }
    PlaySoundW((const wchar_t *)&tone, NULL, SND_MEMORY | SND_SYNC | SND_NODEFAULT);
}

static void beep(void) {
    if (!beep_hook[0]) {
        play_tone();                        /* no sound device: it just fails */
        return;
    }
    HANDLE file = CreateFileW(beep_hook, FILE_APPEND_DATA, FILE_SHARE_READ, NULL, OPEN_ALWAYS,
                              FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return;
    DWORD written;
    WriteFile(file, "beep\n", 5, &written, NULL);
    CloseHandle(file);
}

struct window_search { DWORD pid; int found; };

static BOOL CALLBACK visible_window(HWND window, LPARAM value) {
    struct window_search *search = (struct window_search *)value;
    DWORD owner = 0;
    GetWindowThreadProcessId(window, &owner);
    if (owner != search->pid || !IsWindowVisible(window)) return TRUE;
    search->found = 1;
    return FALSE;
}

/* Wait for a program that says nothing of its progress, beeping while it takes long. */
static DWORD wait_beeping(HANDLE process, DWORD pid) {
    for (;;) {
        ULONGLONG began = GetTickCount64();
        DWORD status = WaitForSingleObject(process, beep_left);
        if (status != WAIT_TIMEOUT) {
            ULONGLONG spent = GetTickCount64() - began;
            beep_left = spent < beep_left ? beep_left - (DWORD)spent : 0;
            return status;
        }
        struct window_search search = {pid, 0};
        EnumWindows(visible_window, (LPARAM)&search);
        if (!search.found) beep();
        beep_left = beep_every;
    }
}

/* Start exe with args. wait: block until it ends and return its exit code; else 0 once started.
 * job: when not NULL the child runs inside it (killed with this bootstrap if it is killed).
 * started, when not NULL: whether the program ran, so a returned code is its own and not the reason
 * it could not be started. */
static DWORD run(const wchar_t *exe, const wchar_t *args, const wchar_t *working, int wait, HANDLE job,
                 int *started) {
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    si.cb = sizeof(si);
    if (started) *started = 0;
    if (!safe_path(exe)) return ERROR_CANT_ACCESS_FILE;
    if (swprintf(command, CAP * 2, L"\"%ls\" %ls", exe, args) < 0) return ERROR_BUFFER_OVERFLOW;
    if (!CreateProcessW(exe, command, NULL, NULL, FALSE, job ? CREATE_SUSPENDED : 0, NULL, working, &si, &pi))
        return GetLastError();
    if (started) *started = 1;
    if (job) {
        AssignProcessToJobObject(job, pi.hProcess);   /* best effort: an older Windows refuses nested jobs */
        ResumeThread(pi.hThread);
    }
    CloseHandle(pi.hThread);
    DWORD result = 0;
    if (wait) {
        result = ERROR_GEN_FAILURE;
        if (wait_beeping(pi.hProcess, pi.dwProcessId) == WAIT_OBJECT_0) GetExitCodeProcess(pi.hProcess, &result);
    }
    CloseHandle(pi.hProcess);
    return result;
}

static int exists_or_unknown(const wchar_t *name) {
    swprintf(path, CAP, L"%ls\\.recovery\\%ls", root, name);
    if (GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES) return 1;
    DWORD error = GetLastError();
    return error != ERROR_FILE_NOT_FOUND && error != ERROR_PATH_NOT_FOUND;
}

/* 0: start the app (*tried: something was pending, so the rescue runtime ran and recovered it, or
 * could not be started and the app has to judge for itself); else the rescue runtime's failure code. */
static DWORD recover(int *tried) {
    *tried = 0;
    if (!exists_or_unknown(L"transaction.json") && !exists_or_unknown(L"transaction.json.prev")
            && !exists_or_unknown(L"armed"))
        return 0;
    wchar_t recovery_args[CAP + 64];
    wchar_t recovery_directory[CAP];
    swprintf(path, CAP, L"%ls\\.recovery\\runtime\\" APP, root);
    swprintf(recovery_directory, CAP, L"%ls\\.recovery\\runtime", root);
    swprintf(recovery_args, CAP + 64, L"--recover-update \"%ls\"", root);
    int started;
    DWORD result = run(path, recovery_args, recovery_directory, 1, NULL, &started);
    if (!started) {
        /* Refusing here would leave the app closed after every update, the finished ones too.
         * Not a bootstrap-error note: the app would report it at every such start. */
        char text[256];
        int length = snprintf(text, sizeof(text),
                              "The recovery runtime could not be started (Windows code %lu). Uncle Farmer was "
                              "started to check the update itself.\r\n", (unsigned long)result);
        if (length > 0 && length < (int)sizeof(text))
            record(L"bootstrap-recovery-not-started.txt", CREATE_ALWAYS, text, length);
    } else if (result) {
        failure(L"Recovery runtime .recovery\\runtime\\UncleFarmer.exe failed; preserve the journals and backups",
                L"La r\u00e9paration de la mise \u00e0 jour (.recovery\\runtime\\UncleFarmer.exe) a \u00e9chou\u00e9 ; "
                L"conservez les journaux et les sauvegardes", result, 0);
        return result;      /* Fail closed. Never launch a mixed installation. */
    }
    *tried = 1;
    return 0;
}

static int start_app(const wchar_t *args) {
    int tried;
    DWORD result = recover(&tried);
    if (result) return (int)result;
    wchar_t extra[CAP];
    /* --recovered: the app must not hand an unfinished update back to this bootstrap again */
    swprintf(path, CAP, L"%ls\\" APP, root);
    if (swprintf(extra, CAP, L"%ls%ls", tried ? L"--recovered " : L"", args) < 0) result = ERROR_BUFFER_OVERFLOW;
    else result = run(path, extra, root, 0, NULL, NULL);
    if (result) failure(L"Could not start UncleFarmer.exe", L"Impossible de d\u00e9marrer UncleFarmer.exe", result, 0);
    return (int)result;
}

static int plain(const wchar_t *value, const wchar_t *allowed, size_t most);

/* A handle to wait for the process <text> on. While it is held, Windows gives that number to no
 * other process. NULL: *error says why (ERROR_INVALID_PARAMETER: it has already ended). */
static HANDLE waitable(const wchar_t *text, DWORD *error) {
    *error = 0;
    if (!plain(text, L"", 10)) return NULL;
    unsigned long pid = wcstoul(text, NULL, 10);
    if (pid == 0 || pid == GetCurrentProcessId()) return NULL;
    HANDLE process = OpenProcess(SYNCHRONIZE, FALSE, (DWORD)pid);
    if (!process) *error = GetLastError();
    return process;
}

/* Whether what waitable() returned ends within ms (or had already); closes it. denied: the answer
 * when Windows does not let it be waited for, as for a program run with administrator rights. */
static int ends(HANDLE process, DWORD error, DWORD ms, int denied) {
    if (!process)
        return error == ERROR_INVALID_PARAMETER /* already gone */ || (denied && error == ERROR_ACCESS_DENIED);
    DWORD status = WaitForSingleObject(process, ms);
    CloseHandle(process);
    return status == WAIT_OBJECT_0;
}

static int plain(const wchar_t *value, const wchar_t *allowed, size_t most) {
    size_t n = wcslen(value);
    if (n == 0 || n > most) return 0;
    for (const wchar_t *p = value; *p; ++p)
        if (!iswdigit(*p) && !wcschr(allowed, *p)) return 0;
    return 1;
}

/* One spelling per file: full path (separators, "." and ".." resolved), then the long name, since
 * the same folder can be named by its short (8.3) and its long name. Checks compare these only. */
static int long_name(const wchar_t *value, wchar_t *out) {
    wchar_t full[CAP];
    DWORD n = GetFullPathNameW(value, CAP, full, NULL);
    if (n == 0 || n >= CAP) return 0;
    n = GetLongPathNameW(full, out, CAP);
    return n > 0 && n < CAP;
}

static int refuse_update(void) {
    failure(L"Invalid update request", L"La demande de mise \u00e0 jour n'est pas valide", ERROR_INVALID_PARAMETER, 1);
    return ERROR_INVALID_PARAMETER;
}

static int update(wchar_t **argv) {
    static wchar_t copier[CAP];
    const wchar_t *pid = argv[3], *version = argv[4], *token = argv[5];
    wchar_t staging[CAP], working[CAP], args[CAP + 256];
    if (wcslen(argv[2]) >= CAP || !long_name(argv[2], copier)) {
        failure(L"The update's copier is missing", L"Le programme de copie de la mise \u00e0 jour est introuvable",
                ERROR_FILE_NOT_FOUND, 1);
        return ERROR_FILE_NOT_FOUND;
    }
    size_t name_length = wcslen(L"\\" APP), copier_length = wcslen(copier);
    swprintf(staging, CAP, L"%ls\\update\\new\\", root);
    /* only the staged release's own app, inside this installation's update\new folder */
    if (copier_length >= CAP || _wcsnicmp(copier, staging, wcslen(staging)) != 0
            || wcsstr(copier, L"\\..\\") || wcschr(copier, L'/')
            || copier_length <= name_length || _wcsicmp(copier + copier_length - name_length, L"\\" APP) != 0
            || !plain(pid, L"", 10) || !plain(version, L".-abcdefghijklmnopqrstuvwxyz", 64)
            || !plain(token, L"abcdef", 32) || wcslen(token) != 32)
        return refuse_update();
    wcscpy(working, copier);
    *wcsrchr(working, L'\\') = 0;
    swprintf(args, CAP + 256, L"--apply-update \"%ls\" %ls %ls %ls --bootstrap", root, pid, version, token);
    /* The app's cancel kills this bootstrap; the job then takes the paused copier with it. */
    HANDLE job = CreateJobObjectW(NULL, NULL);
    if (job) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits));
    }
    /* opened now, while the old app surely runs (it waits for the copier): after the copier, its
     * number may already be another process's */
    DWORD old_error;
    HANDLE old_app = waitable(pid, &old_error);
    int started;
    DWORD result = run(copier, args, working, 1, job, &started);
    if (job) CloseHandle(job);       /* the copier has ended: nothing left for the job to kill */
    /* the copier withheld the restart and logged why (started: 3 is also a CreateProcessW error) */
    if (started && result == RESTART_WITHHELD) return (int)result;
    if (result) {
        char text[256];
        int length = snprintf(text, sizeof(text),
                              "The update copier stopped unexpectedly (code %lu); the update may not have been "
                              "applied.\r\n", (unsigned long)result);
        if (length > 0 && length < (int)sizeof(text)) error_note(text, length);
        /* It did not say whether the app may start. While the app that asked is still open there is
         * nothing to start: it sees this bootstrap end and says that the update failed. */
        if (!ends(old_app, old_error, OLD_APP_MS, 0)) return (int)result;
    } else if (old_app) {
        CloseHandle(old_app);
    }
    return start_app(L"");      /* puts a half-done update back first, or stays closed and says so */
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR args, int show) {
    (void)instance; (void)previous; (void)show;
    beep_setup();
    DWORD n = GetModuleFileNameW(NULL, root, CAP);
    if (!n || n >= CAP) {
        root[0] = 0;
        failure(L"Uncle Farmer's folder could not be read", L"Le dossier d'Uncle Farmer n'a pas pu \u00eatre lu",
                ERROR_BAD_PATHNAME, 0);
        return ERROR_BAD_PATHNAME;
    }
    static wchar_t program[CAP];
    wcscpy(program, root);
    wchar_t *slash = wcsrchr(root, L'\\');
    if (slash) *slash = 0;
    if (!slash || !safe_path(program)) {
        failure(L"This folder cannot be used: it is a link or junction",
                L"Ce dossier ne peut pas \u00eatre utilis\u00e9 : c'est un lien ou une jonction",
                ERROR_BAD_PATHNAME, 0);
        return ERROR_BAD_PATHNAME;
    }
    if (long_name(root, path)) wcscpy(root, path);
    if (wcslen(root) + 128 >= CAP) {
        failure(L"The path of Uncle Farmer's folder is too long", L"Le chemin du dossier d'Uncle Farmer est trop long",
                ERROR_BUFFER_OVERFLOW, 0);
        return ERROR_BUFFER_OVERFLOW;
    }
    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    /* a mode with the wrong number of arguments is refused, never passed on to the app */
    if (argv && argc > 1 && wcscmp(argv[1], L"--update") == 0) return argc == 6 ? update(argv) : refuse_update();
    if (argv && argc > 1 && wcscmp(argv[1], L"--relaunch") == 0) {
        if (argc != 3) {
            failure(L"Invalid request", L"La demande n'est pas valide", ERROR_INVALID_PARAMETER, 0);
            return ERROR_INVALID_PARAMETER;
        }
        /* a process that cannot be waited for does not stop the restart: the app and the journal
         * guard themselves against one that still runs */
        DWORD error;
        HANDLE process = waitable(argv[2], &error);
        if (!ends(process, error, WAIT_MS, 1)) {
            failure(L"The process to wait for did not end",
                    L"Le programme que l'on attendait ne s'est pas ferm\u00e9", WAIT_TIMEOUT, 0);
            return WAIT_TIMEOUT;
        }
        return start_app(L"");
    }
    return start_app(args);
}
