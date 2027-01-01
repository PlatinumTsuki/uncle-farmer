package unclefarmer.agent;

/**
 * How often the connection was lost right after a step no unchanged client makes (FreeWalk).
 *
 * The server may answer such a step by setting our character back, which they count, or by ending the
 * connection. One loss proves nothing: servers restart and lines drop. MOST of them within the time it
 * takes to make `among` such steps is no accident, and then it isn't done again until the game is started
 * again: not only until the next login, as that would lose every connection the bot makes after it.
 */
final class Losses {
    static final int MOST = 2;
    /** A line that died tells us so after a long silence; a server that ends the connection was just talking. */
    static final long QUIET_MS = 3000L;

    private final long among;
    private int lost;
    private long from;                 // how many of those steps had been made at the first of the losses

    Losses(long among) {
        this.among = among;
    }

    /** The connection was ended, by the server or by the line, right after such a step. made: how many of
     *  them so far. True when that is once too often. */
    synchronized boolean again(long made) {
        if (lost == 0 || made - from > among) {
            lost = 0;
            from = made;
        }
        return ++lost >= MOST;
    }

    synchronized void forget() {
        lost = 0;
    }
}
