package unclefarmer.agent;

import java.awt.Frame;
import java.io.File;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * Starts one of the game's already saved accounts and chooses a known character without keyboard
 * input. The game continues to own its saved credential file; its bytes stay in the game JVM and
 * are never converted to text, returned, logged, or saved by Uncle Farmer.
 */
final class AutomaticLogin {

    private static final Pattern EMAIL = Pattern.compile("[A-Z0-9._%+-]+@[A-Z0-9.-]+\\.[A-Z]{2,}",
            Pattern.CASE_INSENSITIVE);
    private static final long PICKER_TIMEOUT_MILLIS = 30000L;
    private static final long WORLD_TIMEOUT_MILLIS = 30000L;
    private static final Object LOCK = new Object();
    /** A login still going after this long hangs in the game's own connecting (game.w, through a proxy,
     *  waits for the server's key with no limit): another one may start. Its own steps end within about 60 s. */
    static final long HUNG_MILLIS = 180000L;
    private static volatile boolean running;
    private static long runningSince;
    private static int turn;
    private static volatile String status = "idle";

    private AutomaticLogin() { }

    /** Win.g[0] from here up: the game is still starting (999 while its opening plays, 998 while its
     *  version is checked, 997 while it updates). Under it, the row of the sign-in menu, or of Log in once
     *  in the world. */
    static final int STARTING = 997;

    private static final String SCREEN_UNREADABLE = "{\"ok\":false,\"error\":\"the sign-in screen can't be read\"}";

    /**
     * `gameready`: can a login be started yet? The game's window comes up before its sign-in menu is
     * built (game.Win's constructor), Win.g[0] only leaves 998 once the version is checked (game.bT), and
     * the menu (Win.h) is cleared and built again meanwhile (game.bA, when its server list changes): a
     * login asked then found "no game window" or "server selector is unavailable" (javap 2027-01-01).
     * Ready: the window there, Win.g[0] under STARTING and the menu not empty. Read only.
     */
    static String gameReady() {
        Frame window = Memory.window();
        if (window == null) return notReady("no game window");
        try {
            return readiness(staticField(window.getClass(), "g"), staticField(window.getClass(), "h"));
        } catch (Throwable t) {
            return SCREEN_UNREADABLE;
        }
    }

    /** gameReady() from the sign-in screen's cursor (Win.g) and menu (Win.h). */
    static String readiness(Object cursor, Object menu) {
        if (!(cursor instanceof int[]) || ((int[]) cursor).length == 0 || !(menu instanceof Collection)) {
            return SCREEN_UNREADABLE;                 // another build: the login says for itself
        }
        if (((int[]) cursor)[0] >= STARTING) return notReady("the game is still starting");
        if (((Collection<?>) menu).isEmpty()) return notReady("the sign-in menu isn't there yet");
        return "{\"ok\":true,\"ready\":true}";
    }

    private static String notReady(String why) {
        return "{\"ok\":true,\"ready\":false,\"why\":\"" + Protocol.jsonEscape(why) + "\"}";
    }

    /** The saved account currently in use, or selected at the game's sign-in screen. */
    static String account() {
        String email = connectedAccount();
        if (email == null) email = selectedAccount();
        return email == null ? "{\"ok\":false,\"error\":\"no saved account selected\"}"
                : "{\"ok\":true,\"email\":\"" + Protocol.jsonEscape(email) + "\"}";
    }

    /** Starts the native saved-account connection, then selects only when this ID is in its picker. */
    static String start(String email, String idText, String serverText) {
        final int id;
        final int server = serverNumbered(serverText);
        try {
            id = Integer.parseInt(idText);
        } catch (RuntimeException ignored) {
            return "{\"ok\":false,\"error\":\"invalid character id\"}";
        }
        if (id <= 0) return "{\"ok\":false,\"error\":\"invalid character id\"}";
        if (server == 0) return "{\"ok\":false,\"error\":\"invalid saved server\"}";
        if (email == null || !EMAIL.matcher(email).matches()) {
            return "{\"ok\":false,\"error\":\"invalid saved account\"}";
        }
        synchronized (LOCK) {
            if (busy()) return "{\"ok\":false,\"error\":\"automatic login is already running\"}";
            // A client left over from a logout (Switch account) still names its account while its
            // connection is closed: taken for one connecting, no login was started and the picker
            // never came (live 2026-11-24, a wait's login back: "timed out waiting for character
            // picker" five times). Only a live connection counts as one connecting.
            String connected = connectionAlive() ? connectedAccount() : null;
            if (connected != null && !connected.equalsIgnoreCase(email)) {
                return "{\"ok\":false,\"error\":\"another saved account is already connecting\"}";
            }
            if (connected == null && playerLoggingIn()) {
                return "{\"ok\":false,\"error\":\"" + PLAYERS_LOGIN + "\"}";
            }
            if (connected == null) {
                String problem = selectSavedServer(server);
                if (problem == null && !new File("user", email).isFile()) problem = "this is not a saved account";
                if (problem != null) return "{\"ok\":false,\"error\":\"" + Protocol.jsonEscape(problem) + "\"}";
            }
            final int mine = begin("waiting for character picker");
            if (!waitForPicker(id, connected == null ? email : null, mine)) return "{\"ok\":false,\"error\":\"automatic login could not start\"}";
        }
        return "{\"ok\":true,\"id\":" + id + ",\"state\":\"waiting for character picker\"}";
    }

    /** Is a login under way (and not hung)? Under LOCK. */
    private static boolean busy() {
        return running && System.currentTimeMillis() - runningSince < HUNG_MILLIS;
    }

    /** A login begins: its turn, which end() takes back. Under LOCK. */
    private static int begin(String step) {
        running = true;
        runningSince = System.currentTimeMillis();
        status = step;
        return ++turn;
    }

    /** The login of that turn is over; one that hung and was passed by says nothing any more. */
    private static void end(int mine) {
        synchronized (LOCK) {
            if (turn == mine) running = false;
        }
    }

    /** The login of that turn died of something it did not catch: it is over and says why. One that hung
     *  and was passed by (a newer login has its turn) says nothing: the status is the newer one's. */
    private static void failed(int mine, Throwable t) {
        synchronized (LOCK) {
            if (turn != mine) return;
            status = "failed: " + t.getClass().getSimpleName();
            running = false;
        }
    }

    /** Starts a login's thread: false when the game has no memory left for one (it would have
     *  counted as running for ever). Under LOCK. */
    private static boolean launch(final Runnable login, String name, final int mine) {
        try {
            Thread worker = new Thread(new Runnable() {
                @Override public void run() {
                    try {
                        login.run();
                    } catch (Throwable t) {
                        // What the login itself did not catch (it catches the interruption): without
                        // this the thread died with the status still "logging in" for whoever asks.
                        Log.failure("automatic login", t);        // its message may name the account
                        failed(mine, t);
                    }
                }
            }, name);
            worker.setDaemon(true);
            worker.start();
            return true;
        } catch (Throwable t) {
            Log.error("starting the login", t);
            end(mine);
            return false;
        }
    }

    static String status() {
        return "{\"ok\":true,\"running\":" + running + ",\"status\":\""
                + Protocol.jsonEscape(status) + "\"}";
    }

    /**
     * Logs a dropped game back in: the sign-in screen again (whatever message is over it), the
     * selected account's native Login path, and the character brought back into the world. The game
     * puts it straight back when it still knows who was playing; after a login elsewhere it has
     * forgotten (game.i.E is 0) and shows the account's characters, as after any login. Only the
     * first was waited for, so a character taken that way never came back (live 2026-12-02:
     * connected, no character, "timed out loading character").
     *
     * Connected with no character yet (the list still up, or the server's queue before it), nothing
     * is logged in again: the character is only chosen.
     */
    static String reconnect(final String idText, String account, final String serverText) {
        final int id;
        try { id = Integer.parseInt(idText); } catch (RuntimeException ignored) { return "{\"ok\":false,\"error\":\"invalid character id\"}"; }
        final String connected = connectedAccount();
        // The account the bot names first: once a try has failed the game has forgotten which one it
        // was on, and the sign-in screen may show another of the player's.
        final String email = isSaved(account) ? account : connected == null ? selectedAccount() : connected;
        if (id <= 0 || email == null) return "{\"ok\":false,\"error\":\"no saved account selected\"}";
        synchronized (LOCK) {
            if (busy()) return "{\"ok\":false,\"error\":\"automatic login is already running\"}";
            // A character the server took away for a while (op 33, back with op 32) leaves the
            // connection up: a second login on top of it would open another connection beside the
            // live one. Only a dropped connection is logged in again.
            final boolean connectedYet = connectionAlive();
            // (nor is one whose login is only in the server's queue: the old world is still up behind it)
            if (connectedYet && selfKnown() && !isLeftBehind(Memory.selfObject())) return "{\"ok\":false,\"error\":\"the game is still connected\"}";
            // After a connection reset the game makes a new connection by itself (game.o): two at
            // once mix up their keys, or put each other out.
            if (!connectedYet && gameReconnecting()) {
                return "{\"ok\":false,\"error\":\"the game is connecting again by itself\"}";
            }
            if (!connectedYet && playerLoggingIn()) return "{\"ok\":false,\"error\":\"" + PLAYERS_LOGIN + "\"}";
            final Object left = Memory.selfObject();      // the character the dropped world still shows
            final int mine = begin("logging in");
            if (!launch(new Runnable() { @Override public void run() {
                try {
                    String problem = null;
                    if (!connectedYet) {
                        leftBehind = left;
                        // (the player may have moved the sign-in screen's Server row during a long wait)
                        int server = serverNumbered(serverText);
                        String other = server == 0 ? null : selectSavedServer(server);
                        if (other != null) Log.info("reconnect: " + other + ", using the one selected");
                        problem = connect(email);
                    }
                    if (problem == null) enterWorld(id, left);
                    else status = problem;
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                    status = "cancelled";
                } finally {
                    end(mine);
                }
            } }, "Uncle Farmer reconnect", mine)) return "{\"ok\":false,\"error\":\"the login could not start\"}";
        }
        return "{\"ok\":true,\"id\":" + id + "}";
    }

    /**
     * After a reconnect's login: the character straight back in the world (a new one, not the one
     * the dropped world left behind), or the account's characters, where it is chosen. Ends at once
     * when the server refuses the login.
     */
    /** The character a dropped connection left in the game's world, until another one is in. */
    private static volatile Object leftBehind;

    /** Is this our character as a dropped connection left it? A login that got no further than its
     *  connection made that old world look alive again: the bot went on in it, with nobody there. */
    static boolean isLeftBehind(Object me) {
        return me != null && me == leftBehind;
    }

    /** The account's own login, from a clean sign-in form: null once its connection is up, else why not. */
    private static String connect(String email) {
        if (!serverAnswers()) return "the server doesn't answer";
        // Looking for it took seconds, in which the player may have logged in.
        if (connectionAlive()) return null;
        if (playerLoggingIn()) return PLAYERS_LOGIN;
        ChannelHunter.closeForgotten(null);
        World.forgetAnswers();
        backToSignIn();                 // (a login that failed before leaves its message over the form)
        closeMenus();
        return startSavedAccount(email);
    }

    static final int ANSWER_MILLIS = 4000;

    /**
     * Does anything answer at the addresses the game would try (game.w)? Asked with a plain socket
     * first: each connection the game itself fails to make leaves a network group with a thread and
     * dozens of sockets behind, and a server away for hours took every one the PC has. True when the
     * addresses can't be read: the game then finds out itself.
     */
    private static boolean serverAnswers() {
        List<InetSocketAddress> where;
        try {
            where = addresses(staticField(Class.forName("game.aJ"), "b"));
        } catch (Throwable t) {
            return true;
        }
        if (where.isEmpty()) return true;
        for (InetSocketAddress address : where) {
            if (answers(address, ANSWER_MILLIS)) return true;
        }
        return false;
    }

    static boolean answers(InetSocketAddress address, int millis) {
        Socket socket = new Socket();
        try {
            // (by name each time: a server may come back at another address)
            socket.connect(new InetSocketAddress(address.getHostString(), address.getPort()), millis);
            return true;
        } catch (Throwable t) {
            return false;
        } finally {
            try {
                socket.close();
            } catch (java.io.IOException ignored) { }
        }
    }

    /** The addresses of the chosen server (game.aT: c = {server id: {order: [game.aS a host, b port]}},
     *  d = the chosen id, b = the servers; without the chosen one the game takes the last of them). */
    static List<InetSocketAddress> addresses(Object serverList) {
        List<InetSocketAddress> out = new ArrayList<InetSocketAddress>();
        Object every = field(serverList, "c");
        if (!(every instanceof Map)) return out;
        Object groups = ((Map<?, ?>) every).get(field(serverList, "d"));
        Object servers = field(serverList, "b");
        if (groups == null && servers instanceof List && !((List<?>) servers).isEmpty()) {
            List<?> rows = (List<?>) servers;
            groups = ((Map<?, ?>) every).get(field(rows.get(rows.size() - 1), "a"));
        }
        if (!(groups instanceof Map)) return out;
        for (Object group : ((Map<?, ?>) groups).values()) {
            if (!(group instanceof Collection)) continue;
            for (Object address : new ArrayList<Object>((Collection<?>) group)) {
                Object host = field(address, "a"), port = field(address, "b");
                if (host instanceof String && port instanceof Integer) {
                    out.add(InetSocketAddress.createUnresolved((String) host, ((Integer) port).intValue()));
                }
            }
        }
        return out;
    }

    /** Ends a connection that nothing came from: a relay answers for a server that is away, and that
     *  connection stays dead when the server is back. Not while a window is up (the server's queue). */
    private static boolean endIfSilent() {
        Frame window = Memory.window();
        Object menus = field(window == null ? null : field(window, Memory.WIN_WORLD), "U");
        if (menus instanceof Collection && !((Collection<?>) menus).isEmpty()) return false;
        return closeChannel();
    }

    /** A request answered this recently: the server is there. */
    static final long ANSWERING_MILLIS = 30000L;

    /** `endconnection`: a server that died may leave the connection open for hours (live 2026-12-01: an
     *  hour and a half), with the world still up and nothing in it working. Ended, it can be logged in
     *  to again. Refused while the server answers. */
    static String endDead() {
        synchronized (LOCK) {
            long answered = World.answered(System.currentTimeMillis());
            if (answered < 0L) return "refused: the server hasn't answered anything yet";      // (a new connection)
            if (answered < ANSWERING_MILLIS) return "refused: the server answers";
            if (busy() || playerLoggingIn()) return "refused: a login is under way";
            boolean up = connectionAlive();
            Log.info("ending the connection: the server answered nothing for " + answered + " ms");
            boolean closed = up && closeChannel();
            if (ChannelHunter.closeForgotten(null) > 0 || closed) return "ended";
            return up ? "refused: the connection couldn't be ended" : "refused: the connection is closed already";
        }
    }

    /** 1 or 2 for "S1" or "S2", 0 for anything else. */
    static int serverNumbered(String text) {
        return "S1".equalsIgnoreCase(text) ? 1 : "S2".equalsIgnoreCase(text) ? 2 : 0;
    }

    private static boolean closeChannel() {
        try {
            Object channel = field(Class.forName("game.N").getMethod("a").invoke(null), "c");
            if (channel == null) return false;
            Method close = channel.getClass().getMethod("close");
            close.setAccessible(true);
            close.invoke(channel);
            return true;
        } catch (Throwable t) {
            Log.error("ending a silent connection", t);
            return false;
        }
    }

    /** Does the game know which character it plays? Not after a login elsewhere, nor at the list. */
    private static boolean selfKnown() {
        try {
            return Memory.selfId() != 0;
        } catch (Memory.Unavailable e) {
            return false;
        }
    }

    /** Is the game making a new connection of its own (game.o.exceptionCaught, in its network thread)? */
    private static boolean gameReconnecting() {
        for (StackTraceElement[] stack : Thread.getAllStackTraces().values()) {
            if (reconnecting(stack)) return true;
        }
        return false;
    }

    static final String PLAYERS_LOGIN = "a login by hand is under way";
    private static final String OUR_THREADS = "Uncle Farmer";

    /** Is the player's own Log in under way? The game's key thread (game.bU) hangs in it until the server
     *  answers or isn't found, keeping every key pressed meanwhile for afterwards: ours would come on top
     *  of it. (Nor beside the game's own new connection: game.o's exceptionCaught is in there too.) */
    private static boolean playerLoggingIn() {
        for (Map.Entry<Thread, StackTraceElement[]> e : Thread.getAllStackTraces().entrySet()) {
            if (connecting(e.getKey().getName(), e.getValue())) return true;
        }
        return false;
    }

    /** Is this thread in the game's connecting (game.w's constructor), and not one of ours? */
    static boolean connecting(String thread, StackTraceElement[] stack) {
        if (thread.startsWith(OUR_THREADS)) return false;
        for (StackTraceElement e : stack) {
            if (e.getClassName().equals("game.w") && e.getMethodName().equals("<init>")) return true;
        }
        return false;
    }

    /** One of the game's saved accounts? */
    private static boolean isSaved(String account) {
        return account != null && EMAIL.matcher(account).matches() && new File("user", account).isFile();
    }

    static boolean reconnecting(StackTraceElement[] stack) {
        for (StackTraceElement e : stack) {
            if (e.getClassName().equals("game.o") && e.getMethodName().equals("exceptionCaught")) return true;
        }
        return false;
    }

    /**
     * The sign-in screen with its cursor on Log in, as the message's "Return to login" leaves it.
     * Enter did that, and only while a message was up: with none (a try that failed before it), it
     * pressed Log in itself, and our own login came on top of the game's.
     */
    private static void backToSignIn() {
        Frame window = Memory.window();
        if (window == null) return;
        try {
            signInForm((int[]) staticField(window.getClass(), "g"));
        } catch (Throwable t) {
            Log.error("going back to the sign-in screen", t);
        }
        pointAtLogin();
    }

    /** Win.g with nothing open over the sign-in form: [1] is the message's row, or 999 in the game
     *  (the game sets that itself at each login). */
    static void signInForm(int[] cursor) {
        for (int n = 1; n < cursor.length; n++) cursor[n] = -1;
    }

    /**
     * Closes the menus the dropped connection left open, as the game does when it changes maps. It
     * keeps them through a kick: a character list among them was taken for the new login's, and a
     * window like the settings kept the new list from ever opening.
     */
    private static void closeMenus() {
        Frame window = Memory.window();
        Object model = window == null ? null : field(window, Memory.WIN_WORLD);
        Object menus = field(model, "U");
        if (!(menus instanceof List)) return;
        synchronized (model) {
            ((List<?>) menus).clear();
        }
    }

    private static void enterWorld(int id, Object left) throws InterruptedException {
        long deadline = System.currentTimeMillis() + PICKER_TIMEOUT_MILLIS;
        while (System.currentTimeMillis() < deadline) {
            if (inWorld(id, left)) {
                status = ready();
                return;
            }
            Object menu = activeCharacterMenu();
            if (menu != null) {
                status = choose(menu, id, left);
                return;
            }
            if (Kicked.at() != 0L) {
                status = refusal();
                return;
            }
            Thread.sleep(50L);
        }
        status = endIfSilent() ? "the server sent nothing" : "waiting in the server's queue";
    }

    /** Chooses the character in the account's picker and waits for its world: the status it ends with. */
    private static String choose(Object menu, int id, Object left) throws InterruptedException {
        if (!hasCharacter(menu, id)) return "character is not in the account picker";
        if (!select(menu, id)) return "character selection could not start";
        status = "loading character";
        if (waitForCharacter(id, left, System.currentTimeMillis() + WORLD_TIMEOUT_MILLIS)) return ready();
        return Kicked.at() != 0L ? refusal() : "timed out loading character";
    }

    /** The server ended this login (its word is forgotten as each one begins). */
    private static String refusal() {
        return "the server ended the login (reason " + Kicked.reason(false) + ")";
    }

    /** The character is in: what ended the connection before is over. */
    private static String ready() {
        Kicked.forget();
        leftBehind = null;
        return "ready";
    }

    /** email: the saved account to log in to first, null when the game is connecting to it already. */
    private static boolean waitForPicker(final int id, final String email, final int mine) {
        return launch(new Runnable() {
            @Override public void run() {
                try {
                    // (here, not in the request: an address that never answers takes the game 20 s)
                    String problem = email == null ? null : connect(email);
                    if (problem != null) {
                        status = problem;
                        return;
                    }
                    long deadline = System.currentTimeMillis() + PICKER_TIMEOUT_MILLIS;
                    while (System.currentTimeMillis() < deadline) {
                        Object menu = activeCharacterMenu();
                        if (menu != null) {
                            status = choose(menu, id, null);
                            return;
                        }
                        if (email != null && Kicked.at() != 0L) {
                            status = refusal();
                            return;
                        }
                        Thread.sleep(50L);
                    }
                    status = email != null && endIfSilent() ? "the server sent nothing"
                            : "timed out waiting for character picker";
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                    status = "cancelled";
                } finally {
                    end(mine);
                }
            }
        }, "Uncle Farmer automatic login", mine);
    }

    /** The picker action only begins loading. Do not let the Python bot read the old empty world. */
    private static boolean waitForCharacter(int id, Object left, long deadline) throws InterruptedException {
        while (System.currentTimeMillis() < deadline) {
            if (inWorld(id, left)) return true;
            if (Kicked.at() != 0L) return false;      // put out again while it loaded
            Thread.sleep(50L);
        }
        return false;
    }

    /** Is the character in the world, and not the one `left` behind by a dropped connection? */
    private static boolean inWorld(int id, Object left) {
        try {
            Object me = Memory.selfObject();
            return me != null && me != left && Memory.selfId() == id
                    && Memory.snapshot().startsWith("{\"ok\":true");
        } catch (Memory.Unavailable ignored) {
            return false;
        }
    }

    /**
     * Selects the same server state the native Server row's Left/Right action writes, without
     * moving the user's menu focus or sending an input event.  The saved-account constructor
     * itself always receives byte 1 (as the normal Login action does).
     */
    private static String selectSavedServer(final int wanted) {
        final Frame window = Memory.window();
        if (window == null) return "no game window";
        try {
            final Object screens = staticField(window.getClass(), "h");
            if (!(screens instanceof List)) return "server selector is unavailable";
            final List<?> entries = (List<?>) screens;
            int found = -1;
            for (int n = 0; n < entries.size(); n++) {
                Object entry = entries.get(n);
                Object kind = field(entry, "a");
                if (kind instanceof Integer && ((Integer) kind).intValue() == 23) {
                    found = n;
                    break;
                }
            }
            if (found < 0) return "server selector is unavailable";
            final Object serverEntry = entries.get(found);
            final Object serverList = staticField(Class.forName("game.aJ"), "b");
            final Object servers = field(serverList, "b");
            if (!(servers instanceof List)) return "server selector is unavailable";
            final Object selectedServer = routeFor((List<?>) servers, field(serverList, "d"), wanted);
            if (selectedServer == null) return "saved server is unavailable";
            final Object label = field(selectedServer, "c");
            final Object rowId = field(selectedServer, "a");
            if (!(label instanceof String) || !(rowId instanceof Integer)) return "saved server is unavailable";
            final int row = ((Integer) rowId).intValue();
            synchronized (serverList) {
                setField(serverList, "d", Integer.valueOf(row));
                setField(serverEntry, "d", Integer.valueOf(row));
                setField(serverEntry, "c", label);
            }
            Object selected = field(serverEntry, "d");
            Object active = field(serverList, "d");
            return selected instanceof Integer && ((Integer) selected).intValue() == row
                    && active instanceof Integer && ((Integer) active).intValue() == row ? null
                    : "could not select the saved server";
        } catch (Throwable ignored) {
            return "could not select the saved server";
        }
    }

    /**
     * The Server row's entry for the wanted server (1 or 2) by the player's own route: each route
     * (Direct Connection, Tokyo Relay-A, Frankfurt Relay...) has a row per server, the label
     * starting with the server's number ("1 (Frankfurt Relay)", "2: Journey Of Landscapes
     * (Frankfurt Relay)"; read live 2026-11-26). The row already up when it is that server; else
     * that server on the same route; else the row whose id is the server's (the direct connection).
     */
    static Object routeFor(List<?> servers, Object chosenId, int wanted) {
        Object current = null;
        Object byId = null;
        for (Object server : servers) {
            Object id = field(server, "a");
            if (id != null && id.equals(chosenId)) current = server;
            if (id instanceof Integer && ((Integer) id).intValue() == wanted) byId = server;
        }
        if (current != null && serverNumber(field(current, "c")) == wanted) return current;
        String route = current == null ? null : route(field(current, "c"));
        if (route != null) {
            for (Object server : servers) {
                Object label = field(server, "c");
                if (serverNumber(label) == wanted && route.equals(route(label))) return server;
            }
        }
        return byId;
    }

    /** The server a Server row's label names: its first number ("1 (Tokyo Relay-A)" -> 1), or -1. */
    static int serverNumber(Object label) {
        if (!(label instanceof String)) return -1;
        String s = ((String) label).trim();
        int n = 0;
        while (n < s.length() && Character.isDigit(s.charAt(n))) n++;
        if (n == 0 || n > 3) return -1;
        return Integer.parseInt(s.substring(0, n));
    }

    /** The route in a Server row's label: the text in its last parentheses, trimmed, or null. */
    static String route(Object label) {
        if (!(label instanceof String)) return null;
        String s = (String) label;
        int open = s.lastIndexOf('(');
        int close = s.lastIndexOf(')');
        return open >= 0 && close > open ? s.substring(open + 1, close).trim() : null;
    }

    /**
     * The game's own server choice, read only: the id the sign-in screen's Server row has chosen
     * (game.aJ.b.d, what selectSavedServer writes) and every server of its list with its simple
     * fields (a = id, c = the label the row shows). It names the server whatever the route to it,
     * where the connection's port changes with each relay. A JSON fragment for `server`, starting
     * with a comma; empty when the list can't be read.
     */
    static String serverChoice() {
        try {
            final Object serverList = staticField(Class.forName("game.aJ"), "b");
            if (serverList == null) return "";
            StringBuilder sb = new StringBuilder();
            Object chosen = field(serverList, "d");
            if (chosen instanceof Integer) sb.append(",\"chosen\":").append(chosen);
            Object servers = field(serverList, "b");
            if (servers instanceof List) {
                for (Object server : new java.util.ArrayList<Object>((List<?>) servers)) {
                    Object id = field(server, "a");
                    if (id != null && id.equals(chosen)) {
                        int number = serverNumber(field(server, "c"));
                        if (number > 0) sb.append(",\"chosen_server\":").append(number);
                        break;
                    }
                }
                sb.append(",\"servers\":[");
                boolean first = true;
                for (Object server : new java.util.ArrayList<Object>((List<?>) servers)) {
                    if (!first) sb.append(',');
                    first = false;
                    simpleFields(server, sb);
                }
                sb.append(']');
            }
            return sb.toString();
        } catch (Throwable ignored) {
            return "";
        }
    }

    /** The number of the server the sign-in screen has chosen (serverChoice's "chosen_server"), or -1. */
    static int chosenServer() {
        try {
            Object serverList = staticField(Class.forName("game.aJ"), "b");
            if (serverList == null) return -1;
            Object chosen = field(serverList, "d");
            Object servers = field(serverList, "b");
            if (chosen == null || !(servers instanceof List)) return -1;
            for (Object server : new java.util.ArrayList<Object>((List<?>) servers)) {
                if (chosen.equals(field(server, "a"))) return serverNumber(field(server, "c"));
            }
        } catch (Throwable ignored) {
            // not this build's sign-in screen: the server isn't known
        }
        return -1;
    }

    /** One object's numbers, booleans and short texts as a JSON object (its game class's own fields). */
    private static void simpleFields(Object o, StringBuilder sb) {
        sb.append('{');
        boolean first = true;
        if (o != null) {
            for (Class<?> k = o.getClass(); k != null && k != Object.class; k = k.getSuperclass()) {
                for (Field f : k.getDeclaredFields()) {
                    if (java.lang.reflect.Modifier.isStatic(f.getModifiers())) continue;
                    Object v;
                    try {
                        f.setAccessible(true);
                        v = f.get(o);
                    } catch (Throwable t) {
                        continue;
                    }
                    String shown;
                    if (v instanceof Number || v instanceof Boolean) shown = String.valueOf(v);
                    else if (v instanceof String) {
                        String s = (String) v;
                        shown = "\"" + Protocol.jsonEscape(s.length() > 80 ? s.substring(0, 80) : s) + "\"";
                    } else continue;
                    if (!first) sb.append(',');
                    first = false;
                    sb.append('"').append(Protocol.jsonEscape(f.getName())).append("\":").append(shown);
                }
            }
        }
        sb.append('}');
    }

    /** Kind of the sign-in screen's Log in entry (game.an.a). */
    static final int LOGIN_ENTRY = 11;

    /**
     * Puts the sign-in screen's cursor (Win.g[0]) on its Log in entry, where the player's own login
     * has it when Enter goes down. Once logged in, the game still reads that cursor for every key
     * (Keys: with g[1] at 999 a key goes on only while the entry under g[0] is of kind 11): left on
     * the account box, as Switch account leaves it, every key of the player's and the bot's alike
     * was dropped and the character could do nothing (live 2026-11-24, after a wait). At the game's
     * first start the cursor is already there, which is why the first login always worked.
     */
    private static void pointAtLogin() {
        Frame window = Memory.window();
        if (window == null) return;
        try {
            Object screens = staticField(window.getClass(), "h");
            Object cursor = staticField(window.getClass(), "g");
            if (!(screens instanceof List) || !(cursor instanceof int[]) || ((int[]) cursor).length == 0) return;
            List<?> entries = (List<?>) screens;
            StringBuilder kinds = new StringBuilder();
            int login = -1;
            for (int n = 0; n < entries.size(); n++) {
                Object kind = field(entries.get(n), "a");
                kinds.append(n).append('=').append(kind).append(' ');
                if (login < 0 && kind instanceof Integer && ((Integer) kind).intValue() == LOGIN_ENTRY) login = n;
            }
            int[] g = (int[]) cursor;
            Log.info("sign-in screen: cursor " + g[0] + ", entries " + kinds.toString().trim()
                    + (login >= 0 ? ", cursor put on " + login : ", no Log in entry"));
            if (login >= 0) g[0] = login;
        } catch (Throwable t) {
            Log.error("putting the sign-in cursor on Log in", t);
        }
    }

    /** The exact native constructor the Login button uses for an existing saved account. */
    private static String startSavedAccount(String email) {
        Frame window = Memory.window();
        if (window == null) return "no game window";
        File savedFile = new File("user", email);
        if (!savedFile.isFile()) return "this is not a saved account";
        Kicked.forget();                  // from here on, the server's word is about this login
        try {
            Object model = field(window, Memory.WIN_WORLD);
            if (model == null) return "game model is not ready";
            Class<?> network = Class.forName("game.N");
            byte[] saved = Files.readAllBytes(savedFile.toPath());
            Constructor<?> connection = network.getConstructor(window.getClass(), model.getClass(), byte.class,
                    String.class, byte[].class, boolean.class, boolean.class);
            Object client = connection.newInstance(window, model, Byte.valueOf((byte) 1), email, saved,
                    Boolean.TRUE, Boolean.TRUE);
            network.getMethod("a", network).invoke(null, client);
            Object bootstrap = Class.forName("game.w").getConstructor().newInstance();
            Object channel = field(bootstrap, "a");
            if (channel == null) {
                network.getMethod("a", network).invoke(null, new Object[] {null});
                return "saved-account connection failed";
            }
            Field clientChannel = network.getDeclaredField("c");
            clientChannel.setAccessible(true);
            clientChannel.set(client, channel);
            startCompanionConnection();
            return null;
        } catch (Throwable ignored) {
            return "saved-account login could not start";
        }
    }

    /** The game's saved-account Login action also starts its companion connection after Netty. */
    private static void startCompanionConnection() throws ReflectiveOperationException {
        Class<?> companion = Class.forName("game.x");
        Object connection = companion.getConstructor().newInstance();
        companion.getMethod("a", companion).invoke(null, connection);
        companion.getMethod("a").invoke(null);
    }

    /** True while the game's current connection (game.N's channel) is open. */
    static boolean connectionAlive() {
        try {
            Object client = Class.forName("game.N").getMethod("a").invoke(null);
            Object channel = field(client, "c");
            return channel != null && DeadLinks.active(channel);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static String connectedAccount() {
        try {
            Class<?> network = Class.forName("game.N");
            Object client = network.getMethod("a").invoke(null);
            Object account = field(client, "f");
            return account instanceof String && EMAIL.matcher((String) account).matches() ? (String) account : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String selectedAccount() {
        Frame window = Memory.window();
        if (window == null) return null;
        try {
            Object screens = staticField(window.getClass(), "h");
            if (!(screens instanceof Collection)) return null;
            for (Object entry : (Collection<?>) screens) {
                Object text = field(entry, "c");
                if (text instanceof String && EMAIL.matcher((String) text).matches()) return (String) text;
            }
        } catch (Throwable ignored) { }
        return null;
    }

    /** The client only accepts an action for the topmost menu, never a stale one. */
    private static Object activeCharacterMenu() {
        Frame window = Memory.window();
        Object model = window == null ? null : field(window, Memory.WIN_WORLD);
        Object menus = field(model, "U");
        if (!(menus instanceof List) || ((List<?>) menus).isEmpty()) return null;
        Object menu = ((List<?>) menus).get(((List<?>) menus).size() - 1);
        Object type = field(menu, "b"), page = field(menu, "c");
        return type instanceof Integer && ((Integer) type).intValue() == 11
                && page instanceof Integer && ((Integer) page).intValue() == 2 ? menu : null;
    }

    /** The picker is a normal dialog grid: find the requested character before selecting it. */
    private static boolean hasCharacter(Object menu, int wanted) {
        Object groups = field(menu, "g");
        if (!(groups instanceof Collection)) return false;
        for (Object group : (Collection<?>) groups) {
            if (group instanceof Collection) {
                for (Object entry : (Collection<?>) group) {
                    if (characterId(entry) == wanted) return true;
                }
            }
        }
        return false;
    }

    /** Calls the client's character-picker action, not the ordinary dialog Enter action. */
    private static boolean select(Object menu, int id) {
        Frame window = Memory.window();
        Object model = window == null ? null : field(window, Memory.WIN_WORLD);
        if (model == null) return false;
        try {
            Method select = model.getClass().getMethod("a", menu.getClass(), window.getClass(), int.class);
            synchronized (model) {
                Object result = select.invoke(model, menu, window, Integer.valueOf(id));
                if (result instanceof Boolean && !((Boolean) result).booleanValue()) return false;
            }
            return true;
        } catch (Throwable error) {
            Log.error("automatic character selection", error);
            return false;
        }
    }

    private static int characterId(Object entry) {
        Object kind = field(entry, "a"), ids = field(entry, "d");
        if (!(kind instanceof Integer) || ((Integer) kind).intValue() != 12
                || !(ids instanceof int[]) || ((int[]) ids).length == 0) return 0;
        return ((int[]) ids)[0];
    }

    private static Object field(Object target, String name) {
        if (target == null) return null;
        try {
            for (Class<?> type = target.getClass(); type != null && type != Object.class; type = type.getSuperclass()) {
                try {
                    Field field = type.getDeclaredField(name);
                    field.setAccessible(true);
                    return field.get(target);
                } catch (NoSuchFieldException ignored) { }
            }
        } catch (Throwable ignored) { }
        return null;
    }

    private static Object staticField(Class<?> type, String name) throws ReflectiveOperationException {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        return field.get(null);
    }

    private static void setField(Object target, String name, Object value) throws ReflectiveOperationException {
        Field field = target.getClass().getDeclaredField(name);
        field.setAccessible(true);
        field.set(target, value);
    }
}
