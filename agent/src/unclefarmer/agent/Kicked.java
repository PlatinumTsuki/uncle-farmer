package unclefarmer.agent;

/**
 * Why the server ended the game's connection.
 *
 * IN op=1 comes just before the game closes its connection (game.N.a(byte[])): one signed byte, the
 * reason, or a text of the server's own. -11: the account was logged in somewhere else and took the
 * character's place ("Account is logging in elsewhere, you have been replaced offline."); -12: the
 * account is banned; -2, -3, -5: the game is too old, the PC's clock is wrong, this PC is refused;
 * -6, -7, -8, -9: no such account, a wrong password, an expired saved one, a login refused; -10: a
 * server error. A dropped line (no internet) sends nothing at all.
 *
 * The reason is the number, so it is the same in every language of the game.
 */
final class Kicked {

    /** A connection still up this long after the server's word is a later one: the word is forgotten. */
    static final long OVER_MS = 3000L;

    /** The account was logged in somewhere else. */
    static final int ELSEWHERE = -11;

    private static volatile int code;
    private static volatile long at;

    private Kicked() { }

    /** An op=1 message: its reason, or 0 for a text. */
    static void inbound(byte[] m) {
        code = m.length == 2 ? m[1] : 0;
        at = System.currentTimeMillis();
        Log.info("the server ended the connection, reason " + (m.length == 2 ? String.valueOf(code) : text(m)));
    }

    /** The server's own words, when it gives some instead of a number (a restart's, it may be). */
    static String text(byte[] m) {
        try {
            return "\"" + new String(m, 1, Math.min(m.length - 1, 300), "GBK").replaceAll("\\s+", " ").trim() + "\"";
        } catch (java.io.UnsupportedEncodingException e) {
            return (m.length - 1) + " bytes of text";
        }
    }

    /** A new login, or a character in the game's world: what ended an earlier connection is over. */
    static void forget() {
        code = 0;
        at = 0L;
    }

    /** The connection was seen up: after a login nobody saw begin, the old reason goes too. */
    static void connected(long now) {
        if (at != 0L && now - at > OVER_MS) forget();
    }

    /** When the last reason came (ms), 0 for none. */
    static long at() {
        return at;
    }

    /** The reason that ended the connection, or 0 while it is up or when none is known. */
    static int reason(boolean alive) {
        return alive ? 0 : code;
    }

    /** The answer to `kicked`: {"ok":true,"code":-11}, code 0 while connected or with no reason. */
    static String json() {
        return "{\"ok\":true,\"code\":" + reason(AutomaticLogin.connectionAlive()) + "}";
    }
}
