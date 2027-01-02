package unclefarmer.agent;

import java.awt.EventQueue;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.TimeoutException;

/**
 * Checks of the agent's safety nets, without the game: the state server's connections (how many, how
 * long, how much), what its log may hold, a reply that stays one line, the pieces of the start-up, and
 * the small things that went wrong in a game that is still running when they happen (a menu text
 * looked up before the class loader was known, a sheet half read, another character's numbers).
 * Run from AgentTests.
 */
final class HardeningTests {

    private static int checks;

    private HardeningTests() { }

    static void run() throws Exception {
        linesAreReadBoundedAndRepliesStayOne();
        theServerAnswersOnlyWhatAuthenticates();
        aReplyWithABreakInItStaysOneLine();
        aConnectionThatSaysNothingIsDropped();
        tooManyConnectionsAreRefused();
        aGameOutOfThreadsDoesNotLeakSockets();
        commandFailuresNeverLogTheText();
        readsWithABadNumberAreAnswered();
        theStartUpGoesOnAfterAFailedPiece();
        aMenuTextIsTranslatedOnceTheLoaderIsKnown();
        theDialogsOwnNpcIsTheBrokerOfASale();
        pointsAndPetBelongToTheirCharacter();
        aSheetWithABadNumberChangesNothing();
        leftCtrlComesOffEvenWhileABoxIsOpen();
        aKeyIsClaimedAndSentInOneStep();
        theEventThreadIsWaitedForNoLongerThanTheTimeout();
        aFailedLoginSaysSo();
        voiceFilesAndAStuckRecording();
        theChatQueueIsBounded();
        System.out.println("hardening tests: " + checks + " checks passed");
    }

    // ---------------------------------------------------------------- helpers

    private static void check(boolean ok, String what) {
        checks++;
        if (!ok) throw new AssertionError(what);
    }

    private static void eq(Object got, Object want, String what) {
        check(got == null ? want == null : got.equals(want), what + ": got " + got + ", want " + want);
    }

    private static byte[] bytes(String s) {
        return s.getBytes(Protocol.UTF8);
    }

    private static byte[] concat(byte[]... parts) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (byte[] p : parts) out.write(p, 0, p.length);
        return out.toByteArray();
    }

    private static byte[] int4(int v) {
        return new byte[] {(byte) (v >>> 24), (byte) (v >>> 16), (byte) (v >>> 8), (byte) v};
    }

    private static InetAddress loopback() throws Exception {
        return InetAddress.getByName("127.0.0.1");
    }

    /** A connected pair: the client's end, and the end the server accepted. */
    private static Socket[] pair(ServerSocket listener) throws Exception {
        Socket client = new Socket(loopback(), listener.getLocalPort());
        Socket accepted = listener.accept();
        client.setSoTimeout(3000);
        return new Socket[] {client, accepted};
    }

    private static String readLine(Socket s) throws IOException {
        return Protocol.readLine(new java.io.BufferedInputStream(s.getInputStream()), 4096);
    }

    /** True when the peer closes: end of stream or a reset, within the socket's timeout. */
    private static boolean closedByPeer(Socket client) {
        try {
            return client.getInputStream().read() == -1;
        } catch (java.net.SocketTimeoutException e) {
            return false;
        } catch (IOException reset) {
            return true;
        }
    }

    private static void sendQuietly(Socket client, byte[] data) {
        try {
            OutputStream out = client.getOutputStream();
            out.write(data);
            out.flush();
        } catch (IOException peerClosed) {
            // the server already hung up: what the caller wants to see
        }
    }

    // ---------------------------------------------------------------- the connection

    private static void linesAreReadBoundedAndRepliesStayOne() throws Exception {
        InputStream in = new ByteArrayInputStream(bytes("one\r\ntwo\n\nlast"));
        eq(Protocol.readLine(in, 10), "one", "a line ends at the line feed, the carriage return before it goes");
        eq(Protocol.readLine(in, 10), "two", "the next");
        eq(Protocol.readLine(in, 10), "", "an empty line is empty, not the end");
        eq(Protocol.readLine(in, 10), "last", "what is left at the end of the stream is a line");
        eq(Protocol.readLine(in, 10), null, "then there is none");
        eq(Protocol.readLine(new ByteArrayInputStream(bytes("héllo\n")), 10), "héllo", "UTF-8");
        try {
            Protocol.readLine(new ByteArrayInputStream(bytes("0123456789ab\n")), 10);
            check(false, "a line over the limit is refused");
        } catch (IOException tooLong) {
            check(true, "a line over the limit is refused");
        }
        eq(Protocol.readLine(new ByteArrayInputStream(bytes("0123456789\n")), 10), "0123456789", "exactly the limit is fine");
        eq(Protocol.oneLine("a\nb\r\nc"), "a\\nb\\r\\nc", "a reply with line breaks is still one line");
        eq(Protocol.oneLine("plain"), "plain", "and one without is as it was");
        eq(Describe.of("a\nb"), "\"a\\nb\"", "a text with a line feed is described on one line");
        eq(Describe.of("t\tr\r"), "\"t\\tr\\r\"", "and so are tabs and carriage returns");
    }

    private static void theServerAnswersOnlyWhatAuthenticates() throws Exception {
        StateServer server = new StateServer("s3cret");
        ServerSocket listener = new ServerSocket(0, 8, loopback());
        try {
            // a first line far over what `auth <secret>` needs: the connection is closed, nothing is kept
            Socket[] a = pair(listener);
            check(server.handOff(a[1]), "a connection gets its thread");
            byte[] junk = new byte[8192];
            java.util.Arrays.fill(junk, (byte) 'x');
            sendQuietly(a[0], junk);
            check(closedByPeer(a[0]), "a first line of 8 KB without an end is cut off");
            a[0].close();

            Socket[] b = pair(listener);
            server.handOff(b[1]);
            sendQuietly(b[0], bytes("auth wrong\n"));
            check(readLine(b[0]).startsWith("refused: "), "a wrong secret is refused");
            check(closedByPeer(b[0]), "and the connection closed");
            b[0].close();

            Socket[] c = pair(listener);
            server.handOff(c[1]);
            sendQuietly(c[0], bytes("auth s3cret\nping\ncasts abc\nsaid 5x\n"));
            java.io.BufferedInputStream in = new java.io.BufferedInputStream(c[0].getInputStream());
            eq(Protocol.readLine(in, 4096), "ok", "the right secret");
            eq(Protocol.readLine(in, 4096), "pong", "a command after it");
            eq(Protocol.readLine(in, 4096), "bad number in: casts abc", "a bad number is answered, the connection goes on");
            eq(Protocol.readLine(in, 4096), "bad number in: said 5x", "also for the next read");
            c[0].close();

            // an authenticated peer may not send a line without an end either
            Socket[] d = pair(listener);
            server.handOff(d[1]);
            sendQuietly(d[0], bytes("auth s3cret\n"));
            java.io.BufferedInputStream din = new java.io.BufferedInputStream(d[0].getInputStream());
            eq(Protocol.readLine(din, 4096), "ok", "authenticated again");
            byte[] big = new byte[(1 << 20) + 4096];
            java.util.Arrays.fill(big, (byte) 'y');
            sendQuietly(d[0], big);
            check(closedByPeer(d[0]), "a command line over a megabyte ends the connection");
            d[0].close();
        } finally {
            listener.close();
        }
    }

    /** The server itself, not only Protocol.oneLine: a carriage return inside a command comes back in its reply. */
    private static void aReplyWithABreakInItStaysOneLine() throws Exception {
        StateServer server = new StateServer("s3cret");
        ServerSocket listener = new ServerSocket(0, 8, loopback());
        try {
            Socket[] a = pair(listener);
            check(server.handOff(a[1]), "a connection gets its thread");
            sendQuietly(a[0], bytes("auth s3cret\nsaid x\ry\nping\n"));
            java.io.BufferedInputStream in = new java.io.BufferedInputStream(a[0].getInputStream());
            eq(Protocol.readLine(in, 4096), "ok", "the right secret");
            eq(Protocol.readLine(in, 4096), "bad number in: said x\\ry", "the reply is one line, the break written out");
            eq(Protocol.readLine(in, 4096), "pong", "and the next reply is the next command's");
            a[0].close();
        } finally {
            listener.close();
        }
    }

    private static void aConnectionThatSaysNothingIsDropped() throws Exception {
        StateServer server = new StateServer("s3cret");
        server.authMs = 300;
        ServerSocket listener = new ServerSocket(0, 8, loopback());
        try {
            Socket[] a = pair(listener);
            server.handOff(a[1]);
            long start = System.currentTimeMillis();
            check(closedByPeer(a[0]), "a connection that never authenticates is dropped");
            check(System.currentTimeMillis() - start < 2500, "after the short time before authenticating, not the idle time");
            a[0].close();
            for (int i = 0; i < 100 && server.openConnections() > 0; i++) Thread.sleep(20);
            eq(server.openConnections(), 0, "and no longer counted");
        } finally {
            listener.close();
        }
    }

    private static void tooManyConnectionsAreRefused() throws Exception {
        StateServer server = new StateServer("s3cret");
        ServerSocket listener = new ServerSocket(0, 128, loopback());
        List<Socket> clients = new ArrayList<Socket>();
        try {
            for (int i = 0; i < StateServer.MAX_CONNECTIONS; i++) {
                Socket[] p = pair(listener);
                clients.add(p[0]);
                check(server.handOff(p[1]), "connection " + (i + 1) + " is taken");
            }
            Socket[] extra = pair(listener);
            check(!server.handOff(extra[1]), "one more than the limit is refused");
            check(closedByPeer(extra[0]), "and closed at once");
            extra[0].close();
            eq(server.openConnections(), StateServer.MAX_CONNECTIONS, "the refused one is not counted");
            for (Socket c : clients) c.close();
            for (int i = 0; i < 200 && server.openConnections() > 0; i++) Thread.sleep(20);
            eq(server.openConnections(), 0, "the connections that closed are given back");
            Socket[] again = pair(listener);
            check(server.handOff(again[1]), "and a new one is taken");
            again[0].close();
        } finally {
            for (Socket c : clients) c.close();
            listener.close();
        }
    }

    private static void aGameOutOfThreadsDoesNotLeakSockets() throws Exception {
        StateServer server = new StateServer("s3cret");
        server.pauseMs = 0;
        final ThreadFactory normal = server.threads;
        server.threads = new ThreadFactory() {
            @Override
            public Thread newThread(Runnable r) {
                return new Thread(r) {
                    @Override
                    public synchronized void start() {
                        throw new OutOfMemoryError("unable to create new native thread");
                    }
                };
            }
        };
        ServerSocket listener = new ServerSocket(0, 128, loopback());
        try {
            for (int i = 0; i < StateServer.MAX_CONNECTIONS + 6; i++) {
                Socket[] p = pair(listener);
                check(!server.handOff(p[1]), "no thread: not taken (" + i + ")");
                check(p[1].isClosed(), "the socket is closed, not left open (" + i + ")");
                check(closedByPeer(p[0]), "and the client sees it (" + i + ")");
                p[0].close();
            }
            eq(server.openConnections(), 0, "a failed start is not counted as a connection");
            server.threads = normal;
            Socket[] ok = pair(listener);
            check(server.handOff(ok[1]), "once threads are back, connections are taken again");
            ok[0].close();
        } finally {
            listener.close();
        }
    }

    // ---------------------------------------------------------------- log, reads

    private static String agentLog(Path dir) throws IOException {
        StringBuilder all = new StringBuilder();
        File[] files = dir.toFile().listFiles();
        if (files != null) for (File f : files) all.append(new String(Files.readAllBytes(f.toPath()), Protocol.UTF8));
        return all.toString();
    }

    private static void deleteAll(Path dir) throws IOException {
        File[] files = dir.toFile().listFiles();
        if (files != null) for (File f : files) Files.deleteIfExists(f.toPath());
        Files.deleteIfExists(dir);
    }

    private static void commandFailuresNeverLogTheText() throws Exception {
        Path dir = Files.createTempDirectory("uf-hardening-log");
        Path before = Log.dir();
        try {
            Log.init(dir);
            Throwable failure = new IllegalStateException("what the player wrote: hello Bob");
            StateServer.logCommandFailure("pm 15241 what the player wrote: hello Bob", failure);
            StateServer.logCommandFailure("TYPE   hello Bob", new RuntimeException("hello Bob", new Error("hello Bob")));
            String log = agentLog(dir);
            check(log.startsWith("Versions: Uncle Farmer=unknown | Agent=" + StateServer.VERSION
                    + System.lineSeparator()), "version header starts the agent log");
            check(log.indexOf("Versions:") == log.lastIndexOf("Versions:"), "only one version header");
            check(!log.contains("hello Bob"), "no word of a command or of an exception's message is logged");
            check(log.contains("command pm") && log.contains("command type"), "the verb is: " + log);
            check(log.contains("java.lang.IllegalStateException"), "and the kind of failure");
            check(log.contains("caused by java.lang.Error"), "and its causes' kinds");
            check(log.contains("HardeningTests.commandFailuresNeverLogTheText"), "and where it was thrown");
        } finally {
            Log.init(before);
            deleteAll(dir);
        }
    }

    private static void readsWithABadNumberAreAnswered() {
        boolean[] armed = {false};
        boolean[] guarded = {false};
        java.util.Set<String> mine = new HashSet<String>();
        String[][] cases = {{"sounds q"}, {"menus zz"}, {"casts abc"}, {"wear 1.5"}, {"report x"}, {"said x"}, {"CASTS abc"}};
        for (String[] c : cases) {
            String reply;
            try {
                reply = StateServer.handle(c[0], armed, mine, guarded);
            } catch (Throwable t) {
                reply = "threw " + t;
            }
            eq(reply, "bad number in: " + c[0], c[0] + " is answered, not thrown");
        }
        check(!StateServer.handle("said 0", armed, mine, guarded).startsWith("bad number"), "a good number still reads");
        check(!StateServer.handle("said", armed, mine, guarded).startsWith("bad number"), "so does none");
    }

    // ---------------------------------------------------------------- start-up

    private static void theStartUpGoesOnAfterAFailedPiece() throws Exception {
        Path dir = Files.createTempDirectory("uf-hardening-start");
        Path before = Log.dir();
        try {
            Log.init(dir);
            final boolean[] ran = {false};
            check(!BotAgent.step("sound control", new Runnable() {
                @Override public void run() { throw new IllegalStateException("broken"); }
            }), "a piece that throws says so");
            check(BotAgent.step("private chat", new Runnable() {
                @Override public void run() { ran[0] = true; }
            }) && ran[0], "and the next piece still runs");
            String log = agentLog(dir);
            check(log.contains("ERROR premain sound control") && log.contains("IllegalStateException"),
                    "the failure is in the log: " + log);
        } finally {
            Log.init(before);
            deleteAll(dir);
        }
    }

    // ---------------------------------------------------------------- the game's texts and numbers

    private static void aMenuTextIsTranslatedOnceTheLoaderIsKnown() {
        String chinese = "中文";
        Dialogs.resetTranslation();
        try {
            eq(Dialogs.english(chinese), chinese, "with no game and no loader yet, the text stays as it is");
            Dialogs.useLoader(HardeningTests.class.getClassLoader());
            eq(Dialogs.english(chinese), "Chinese", "and it is translated from the first read after the loader is known");
        } finally {
            Dialogs.resetTranslation();
        }
    }

    /** A dialog as the game holds it: its NPC's id in the field the agent reads. */
    static final class FakeDialog {
        int a = -44;
        int b = 1;
    }

    private static void theDialogsOwnNpcIsTheBrokerOfASale() throws Exception {
        eq(Dialogs.dialogNpc(new FakeDialog()), -44, "the broker a sale names is the open menu's NPC");
    }

    private static byte[] mapRequest(int self) {
        return concat(Ask.packet(6, self), new byte[] {0, 0});
    }

    private static void pointsAndPetBelongToTheirCharacter() {
        World.outbound(mapRequest(1000));
        World.outbound(new byte[] {23});
        World.inbound(concat(new byte[] {60, 9}, bytes("300;61.0;69.9")));
        World.outbound(Ask.packet(22, 0));
        World.inbound(concat(new byte[] {51}, int4(3000), int4(400)));
        World.inbound(concat(new byte[] {60, 9}, bytes("Shorthair Cat Mittens, level 63, bold, amiability 72.0, HP 98000/100000,"
                + " MP 75000/110000, skill: none")));
        StringBuilder mine = new StringBuilder();
        Points.json(mine, 1000);
        PetInfo.json(mine, 1000);
        String s = mine.toString();
        check(s.contains("\"points\":{\"raw\":\"300\"") && s.contains("\"pet_vitals\":{\"hp\":3000")
                && s.contains("\"pet_info\":{\"name\":\"Shorthair Cat Mittens\""), "the character that asked reads its own: " + s);
        StringBuilder other = new StringBuilder();
        Points.json(other, 2000);
        PetInfo.json(other, 2000);
        eq(other.toString(), "", "after a change of character the last one's points and pet are not read as its own");
    }

    private static byte[] sheet(int id, String hp, String contribution) {
        String text = "(1(Someone)1)|||((," + id + ";))|||Hunter|||;|||male |||. level 79|||HP " + hp + "|||MP 3/4|||"
                + "public area drop 3 hours 25 minutes remaining|||Contribution " + contribution + "|||Morality 2000;white name";
        return concat(new byte[] {62}, bytes(text));
    }

    private static void aSheetWithABadNumberChangesNothing() {
        int us = 1234567;
        World.outbound(mapRequest(us));
        World.inbound(sheet(us, "10/20", "1000"));
        eq(Sheet.hp, 10, "a good sheet is read");
        eq(Sheet.contribution, 1000L, "all of it");
        // HP comes before the number that overflows: it must not stay changed
        World.inbound(sheet(us, "11/21", "99999999999999999999999"));
        eq(Sheet.hp, 10, "a sheet with a number too big for the field leaves the last good one");
        eq(Sheet.maxHp, 20, "in every field");
        eq(Sheet.contribution, 1000L, "also the one that failed");
        World.inbound(sheet(us, "12/22", "1200"));
        eq(Sheet.hp, 12, "and the next good sheet is read as before");
    }

    // ---------------------------------------------------------------- keys

    /** What game.Win holds that Keys.direct reads, as static fields of a class of our own. */
    static final class FakeWin {
        static final Map<Object, Object> e = new HashMap<Object, Object>();
        static final java.util.Set<Object> s = new HashSet<Object>();
        static int w;
        static final BlockingQueue<Object> f = new LinkedBlockingQueue<Object>();
        static final int[] g = {0, 0, 0, 0};
        static final List<Object> h = new ArrayList<Object>();
        static int t;
        static long u;
    }

    private static void setKeysField(String name, String fakeName) throws Exception {
        Field keys = Keys.class.getDeclaredField(name);
        keys.setAccessible(true);
        Field fake = fakeName == null ? null : FakeWin.class.getDeclaredField(fakeName);
        if (fake != null) fake.setAccessible(true);
        keys.set(null, fake);
    }

    private static final String[][] KEYS_FIELDS = {{"pressed", "e"}, {"accepted", "s"}, {"typing", "w"},
        {"queue", "f"}, {"screen", "g"}, {"screens", "h"}, {"lastKey", "t"}, {"lastAt", "u"}};

    private static void leftCtrlComesOffEvenWhileABoxIsOpen() throws Exception {
        for (String[] f : KEYS_FIELDS) setKeysField(f[0], f[1]);
        Method direct = Keys.class.getDeclaredMethod("direct", int.class, int.class, int.class, boolean.class);
        direct.setAccessible(true);
        try {
            FakeWin.e.clear();
            FakeWin.s.add(Integer.valueOf(162));
            FakeWin.s.add(Integer.valueOf(160));
            FakeWin.w = 0;
            eq(direct.invoke(null, 162, 0x1D, 0, true), Boolean.TRUE, "Left Ctrl down is taken");
            check(FakeWin.e.containsKey(Integer.valueOf(162)), "and noted as held");
            FakeWin.w = 3;                        // a text box opens while it is down
            eq(direct.invoke(null, 162, 0x1D, 0x80, false), Boolean.TRUE, "Left Ctrl up is taken");
            check(!FakeWin.e.containsKey(Integer.valueOf(162)),
                    "and let go, as the game's own method does before it looks at the text box");
            eq(direct.invoke(null, 160, 0x2A, 0, true), Boolean.TRUE, "Shift while a box is open is taken");
            check(!FakeWin.e.containsKey(Integer.valueOf(160)), "but not noted: the game follows it only after the box test");
            FakeWin.w = 0;
            direct.invoke(null, 160, 0x2A, 0, true);
            check(FakeWin.e.containsKey(Integer.valueOf(160)), "with no box open it is");
        } finally {
            FakeWin.e.clear();
            FakeWin.s.clear();
            FakeWin.w = 0;
            for (String[] f : KEYS_FIELDS) setKeysField(f[0], null);
        }
    }

    @SuppressWarnings("unchecked")
    private static void aKeyIsClaimedAndSentInOneStep() throws Exception {
        Field f = Keys.class.getDeclaredField("HELD");
        f.setAccessible(true);
        final Map<String, Long> held = (Map<String, Long>) f.get(null);
        held.remove("w");
        held.remove("e");
        held.put("w", Long.valueOf(System.currentTimeMillis()));          // a connection holds w
        Thread release;
        Thread press;
        synchronized (Keys.class) {                                       // a send is under way
            release = new Thread(new Runnable() {
                @Override public void run() { Keys.up("w"); }
            });
            press = new Thread(new Runnable() {
                @Override public void run() { Keys.down("e"); }
            });
            release.start();
            press.start();
            Thread.sleep(300);
            check(held.containsKey("w"), "a release that is waiting to send has not let go of the key's claim yet");
            check(!held.containsKey("e"), "nor has a press that waits taken one");
        }
        release.join(3000);
        press.join(3000);
        check(!held.containsKey("w"), "the release goes through when it can");
        held.remove("e");
    }

    private static void theEventThreadIsWaitedForNoLongerThanTheTimeout() throws Exception {
        final CountDownLatch gate = new CountDownLatch(1);
        EventQueue.invokeLater(new Runnable() {
            @Override public void run() {
                try {
                    gate.await();
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
            }
        });
        final boolean[] ran = {false};
        long start = System.currentTimeMillis();
        try {
            TextInput.onEventThread(new Runnable() {
                @Override public void run() { ran[0] = true; }
            }, 300);
            check(false, "a frozen event thread is a timeout");
        } catch (TimeoutException late) {
            check(System.currentTimeMillis() - start < 3000, "the wait ends at the timeout");
        }
        gate.countDown();
        EventQueue.invokeAndWait(new Runnable() {
            @Override public void run() { }
        });
        check(!ran[0], "a job that timed out never runs afterwards");
        final boolean[] quick = {false};
        TextInput.onEventThread(new Runnable() {
            @Override public void run() { quick[0] = true; }
        }, 3000);
        check(quick[0], "a free event thread runs the job before it returns");
    }

    // ---------------------------------------------------------------- login, voice, chat queue

    private static void aFailedLoginSaysSo() throws Exception {
        Method begin = AutomaticLogin.class.getDeclaredMethod("begin", String.class);
        Method launch = AutomaticLogin.class.getDeclaredMethod("launch", Runnable.class, String.class, int.class);
        begin.setAccessible(true);
        launch.setAccessible(true);
        int mine = (Integer) begin.invoke(null, "logging in");
        launch.invoke(null, new Runnable() {
            @Override public void run() { throw new IllegalStateException("boom"); }
        }, "test login", Integer.valueOf(mine));
        String status = "";
        for (int i = 0; i < 100; i++) {
            status = AutomaticLogin.status();
            if (!status.contains("logging in")) break;
            Thread.sleep(20);
        }
        check(status.contains("\"running\":false") && status.contains("failed: IllegalStateException"),
                "a login that threw is over and says why: " + status);

        // one that hung and was passed by, dying late, must not speak for the login that took its place
        Method end = AutomaticLogin.class.getDeclaredMethod("end", int.class);
        end.setAccessible(true);
        int passedBy = (Integer) begin.invoke(null, "logging in");
        int newer = (Integer) begin.invoke(null, "waiting for character picker");
        launch.invoke(null, new Runnable() {
            @Override public void run() { throw new IllegalStateException("late"); }
        }, "stale login", Integer.valueOf(passedBy));
        for (int i = 0; i < 100 && threadAlive("stale login"); i++) Thread.sleep(20);
        Thread.sleep(50);
        status = AutomaticLogin.status();
        check(status.contains("\"running\":true") && status.contains("waiting for character picker")
                && !status.contains("failed"), "a login passed by says nothing of the newer one: " + status);
        end.invoke(null, Integer.valueOf(newer));
        check(AutomaticLogin.status().contains("\"running\":false"), "the newer login ends as it did");
    }

    private static boolean threadAlive(String name) {
        for (Thread t : Thread.getAllStackTraces().keySet()) {
            if (name.equals(t.getName()) && t.isAlive()) return true;
        }
        return false;
    }

    private static void voiceFilesAndAStuckRecording() throws Exception {
        Path dir = Files.createTempDirectory("uf-hardening-voice");
        try {
            File old = new File(dir.toFile(), "old.wav");
            File fresh = new File(dir.toFile(), "fresh.wav");
            File other = new File(dir.toFile(), "old.txt");
            for (File f : new File[] {old, fresh, other}) Files.write(f.toPath(), new byte[] {1});
            long now = System.currentTimeMillis();
            old.setLastModified(now - 2 * Voice.WAV_KEPT_MS);
            other.setLastModified(now - 2 * Voice.WAV_KEPT_MS);
            eq(Voice.forgetOldWavs(dir.toFile(), now - Voice.WAV_KEPT_MS), 1, "one played message's file is old");
            check(!old.exists() && fresh.exists() && other.exists(), "only the old .wav went");
            eq(Voice.forgetOldWavs(new File(dir.toFile(), "missing"), now), 0, "no folder, nothing to do");
        } finally {
            deleteAll(dir);
        }

        // a recording thread that does not end when asked keeps the microphone line: no second one is opened
        Field recording = Voice.class.getDeclaredField("recording");
        Field captured = Voice.class.getDeclaredField("captured");
        recording.setAccessible(true);
        captured.setAccessible(true);
        final CountDownLatch release = new CountDownLatch(1);
        Thread stuck = new Thread(new Runnable() {
            @Override public void run() {
                try {
                    release.await();
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
            }
        });
        stuck.setDaemon(true);
        stuck.start();
        long wait = Voice.stopWaitMs;
        try {
            Voice.stopWaitMs = 100;
            recording.set(null, stuck);
            captured.set(null, new ByteArrayOutputStream());
            eq(Voice.cancel(), "cancelled", "a recording is cancelled");
            check(recording.get(null) == stuck, "a recording thread still reading is still the recording");
            check(Voice.record().startsWith("error: already recording"), "so another one is not started beside it");
        } finally {
            Voice.stopWaitMs = wait;
            release.countDown();
            stuck.join(2000);
            recording.set(null, null);
            captured.set(null, null);
        }
    }

    private static void theChatQueueIsBounded() {
        int refused = 0;
        for (int i = 0; i < ChatQueue.LIMIT + 20; i++) {
            if (ChatQueue.add(0, 0, "line " + i) < 0) refused++;
        }
        check(refused >= 10, "lines past the limit are turned away: " + refused);
        check(ChatQueue.waiting() <= ChatQueue.LIMIT, "the queue never holds more than the limit: " + ChatQueue.waiting());
        boolean said = false;
        for (int i = 0; i < 5; i++) said |= ChatQueue.add(0, 0, "one more") < 0;
        check(said, "and a full queue says so");
        // a voice message is turned away by the same limit (the queue is full here: nothing has left it yet)
        int guard = 0;
        while (ChatQueue.add(0, 0, "fill") >= 0 && guard++ < 100) {
            // up to the limit
        }
        check(!ChatQueue.addVoice(0, 0, "name", new byte[] {1}), "a voice message is turned away by a full queue");
    }
}
