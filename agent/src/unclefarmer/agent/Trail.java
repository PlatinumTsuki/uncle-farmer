package unclefarmer.agent;

/**
 * The places our character walked through in the last MS, for telling a step the server took back from a
 * place it sent us to: it takes us back to where it had us, which is on our own way.
 *
 * How far back on it: the report of a cast reaches us half a round trip after the server had us stand
 * there, and the server had our place of half a round trip before that; its answer to the step it won't
 * have comes a round trip after the report. So the place is up to two round trips old, not one the report
 * found us at: 1.5 tiles further back for a player 300 ms away.
 *
 * Not synchronized: the meters that hold one are.
 */
final class Trail {
    /** The answer to a step comes within this (a connection as slow as that is hardly playable)... */
    static final long BACK_MS = 1000L;
    /** ... and the place it takes us back to is no older than this. */
    static final long MS = 2L * BACK_MS;
    static final double NEAR = 1.0;           // tiles from one of the places: steps are 0.2 to 0.4 apart
    private static final int PLACES = 80;     // a step goes out every 50 ms, and a stop with it now and then

    private final double[] xs = new double[PLACES];
    private final double[] ys = new double[PLACES];
    private final long[] when = new long[PLACES];
    private int n;                            // places added so far, the last at n - 1 (mod PLACES)

    void add(double x, double y, long now) {
        int i = n++ % PLACES;
        xs[i] = x;
        ys[i] = y;
        when[i] = now;
    }

    void clear() {
        n = 0;
    }

    /** Whether a place is on the way walked in the MS before now. */
    boolean near(double x, double y, long now) {
        for (int i = 0; i < Math.min(n, PLACES); i++) {
            if (now - when[i] <= MS && Math.hypot(x - xs[i], y - ys[i]) <= NEAR) return true;
        }
        return false;
    }
}
