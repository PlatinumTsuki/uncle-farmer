package unclefarmer.agent;

import java.util.Timer;
import java.util.TimerTask;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** `freewalk` against a being that walks, casts and pauses by the game's own rules (game.ak, game.k, game.i.G). */
final class FreeWalkTests {
    private static int checks;

    private FreeWalkTests() { }

    static void run() throws Exception {
        aHeldKeyWalksOnAfterACast();
        unaskedThePauseIsTheGames();
        aKeyLetGoInThePauseStaysLetGo();
        aKeyPressedInThePauseIsTheOneThatWalks();
        anAttackKeyStillDownKeepsItsBit();
        twoCastsAtOnceAreOnePauseLess();
        aBeingTheGameIsDoneWithIsLeftAlone();
        aFailureNeverReachesTheGamesTimer();
        anotherShapeIsRefused();
        itBelongsToTheConnectionsThatAsked();
        theCommandsAreArmedAndTellWhatCameOfIt();
        castsOnTheMoveAreMeasured();
        onlyStepsTakenBackCountAsBack();
        theServersNoHoldsForEveryoneUntilTheNextLogin();
        aFarPlayersStepsTakenBackCountToo();
        failingAgainAndAgainItIsLeftAlone();
        connectionsLostRightAfterSuchAStepEndIt();
        onlyTheGamesOwnConnectionCounts();
        FreeWalk.afresh();
        System.out.println("free walk tests: " + checks + " checks passed");
    }

    private static void check(boolean ok, String what) {
        checks++;
        if (!ok) throw new AssertionError(what);
    }

    private static void eq(Object got, Object want, String what) {
        check(want.equals(got), what + ": got " + got + ", want " + want);
    }

    // ---------------------------------------------------------------- the game's rules, in small

    static class World {
        final Timer beat = new Timer("game", true);
        Timer other;             // the world's second one, for other things
    }

    static class Being {
        final Timer n;
        final Timer o;
        int L;
        private int count;
        int facing;
        boolean gone;
        final AtomicInteger steps = new AtomicInteger();
        final AtomicInteger walks = new AtomicInteger();       // walking tasks alive now
        private TimerTask walk;

        Being(World w) {
            n = w.beat;
            o = w.beat;
        }

        private void start() {
            walks.incrementAndGet();
            walk = new TimerTask() {
                @Override public void run() { if (L == 2) steps.incrementAndGet(); }
                @Override public boolean cancel() {
                    boolean was = super.cancel();
                    if (was) walks.decrementAndGet();
                    return was;
                }
            };
            o.scheduleAtFixedRate(walk, 5L, 5L);
        }

        void keyDown(int way) {
            facing = way;
            if (L >= 4) {
                L |= 2;
                return;
            }
            if (L == 2) walk.cancel();
            L = 2;
            start();
        }

        void keyUp() {
            if (L >= 4) {
                if ((L & 2) == 2) L -= 2;
            } else if (L == 2) {
                walk.cancel();
                L = 0;
            }
        }

        void attackDown() {
            if (L == 2) walk.cancel();
            L |= 4;
        }

        void attackUp() {
            if ((L & 4) != 4) return;
            L -= 4;
            if (L == 2) start();
        }

        void pause() {
            if (gone) return;
            if (L >= 8) {
                count += 1;
                return;
            }
            if (L == 2) walk.cancel();
            L += 8;
        }

        void resume() {
            if (gone) return;
            if (L < 8) return;
            if (count > 0) {
                count -= 1;
                return;
            }
            L -= 8;
            if (L == 2) start();
        }

        int count() {
            return count;
        }
    }

    /** On the game's timer, as every key and cast of the game is. */
    private static <T> T beat(World w, final Callable<T> what) throws Exception {
        final Object[] got = new Object[2];
        final CountDownLatch done = new CountDownLatch(1);
        w.beat.schedule(new TimerTask() {
            @Override public void run() {
                try {
                    got[0] = what.call();
                } catch (Throwable t) {
                    got[1] = t;
                }
                done.countDown();
            }
        }, 0L);
        check(done.await(5, TimeUnit.SECONDS), "the game's timer still runs");
        if (got[1] != null) throw new AssertionError(String.valueOf(got[1]));
        @SuppressWarnings("unchecked") T t = (T) got[0];
        return t;
    }

    /** IN op=41 for a cast of ours: the agent's look, then the game's own task (ten runs, 50 ms apart). */
    private static void cast(World w, final Being me, FreeWalk.Aim aim) {
        if (aim != null && FreeWalk.isOn()) FreeWalk.look(aim);
        w.beat.schedule(new TimerTask() {
            private int run;
            @Override public void run() {
                if (run++ == 0) me.pause();
                else if (run == 10) {
                    me.resume();
                    cancel();
                }
            }
        }, 0L, 50L);
    }

    private static int moves(World w, final Being me) throws Exception {
        return beat(w, new Callable<Integer>() {
            @Override public Integer call() { return Integer.valueOf(me.L); }
        }).intValue();
    }

    private static void down(World w, final Being me, final int way) throws Exception {
        beat(w, new Callable<Void>() {
            @Override public Void call() { me.keyDown(way); return null; }
        });
    }

    private static void up(World w, final Being me) throws Exception {
        beat(w, new Callable<Void>() {
            @Override public Void call() { me.keyUp(); return null; }
        });
    }

    // ---------------------------------------------------------------- the pause

    private static void aHeldKeyWalksOnAfterACast() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim aim = FreeWalk.find(w, me);
        eq(FreeWalk.on("run", aim), "on", "asked for");
        down(w, me, 4);
        for (int i = 0; i < 4; i++) {
            cast(w, me, aim);
            Thread.sleep(60L);
            int before = me.steps.get();
            Thread.sleep(100L);
            check(me.steps.get() - before >= 5, "steps go on well inside the game's 450 ms");
            eq(moves(w, me), 2, "only the walking key's bit is left");
            eq(me.walks.get(), 1, "one walk, never two");
        }
        Thread.sleep(600L);       // every one of the game's own ends has come by now, with nothing to end
        eq(moves(w, me), 2, "the game's own end of the pause changes nothing after ours");
        eq(me.walks.get(), 1, "still one walk");
        up(w, me);
        int stopped = me.steps.get();
        Thread.sleep(60L);
        eq(me.steps.get(), stopped, "and it stops with the key");
        eq(me.walks.get(), 0, "no walk is left behind");
        FreeWalk.off("run");
    }

    private static void unaskedThePauseIsTheGames() throws Exception {
        World w = new World();
        Being me = new Being(w);
        down(w, me, 4);
        cast(w, me, FreeWalk.find(w, me));
        Thread.sleep(80L);
        int before = me.steps.get();
        Thread.sleep(200L);
        eq(me.steps.get(), before, "off: the game holds us still as ever");
        eq(moves(w, me), 10, "with its own bit");
        Thread.sleep(400L);
        eq(moves(w, me), 2, "and lets go itself");
        up(w, me);
    }

    private static void aKeyLetGoInThePauseStaysLetGo() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim aim = FreeWalk.find(w, me);
        down(w, me, 4);
        me.pause();               // the pause is up before the look comes
        up(w, me);
        eq(moves(w, me), 8, "let go in the pause");
        check(FreeWalk.end(aim), "ended");
        eq(moves(w, me), 0, "nothing walks: no key is down");
        eq(me.walks.get(), 0, "no walk that doesn't stop");
        check(FreeWalk.end(aim), "ending it again is harmless");
        eq(me.walks.get(), 0, "and starts nothing");
    }

    private static void aKeyPressedInThePauseIsTheOneThatWalks() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim aim = FreeWalk.find(w, me);
        me.pause();
        down(w, me, 8);
        eq(me.walks.get(), 0, "the game keeps it for after the pause");
        FreeWalk.end(aim);
        eq(me.walks.get(), 1, "then walks");
        eq(me.facing, 8, "the way of the key that is down");
        up(w, me);
    }

    private static void anAttackKeyStillDownKeepsItsBit() throws Exception {
        World w = new World();
        final Being me = new Being(w);
        FreeWalk.Aim aim = FreeWalk.find(w, me);
        down(w, me, 4);
        me.attackDown();
        me.pause();
        eq(moves(w, me), 14, "walking, attacking and held");
        FreeWalk.end(aim);
        eq(moves(w, me), 6, "the attack's own bit isn't ours to take");
        eq(me.walks.get(), 0, "no walk under an attack key");
        me.attackUp();
        eq(moves(w, me), 2, "its release clears it");
        eq(me.walks.get(), 1, "and walks on, once");
        up(w, me);
    }

    private static void twoCastsAtOnceAreOnePauseLess() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim aim = FreeWalk.find(w, me);
        down(w, me, 4);
        me.pause();
        me.pause();
        eq(me.count(), 1, "the second waits its turn");
        FreeWalk.end(aim);
        eq(me.count(), 0, "no pause is owed any more");
        eq(moves(w, me), 2, "both are over");
        eq(me.walks.get(), 1, "one walk");
        up(w, me);
    }

    private static void aBeingTheGameIsDoneWithIsLeftAlone() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim aim = FreeWalk.find(w, me);
        me.pause();
        me.gone = true;
        check(!FreeWalk.end(aim), "not over, and not asked for ever");
        eq(moves(w, me), 8, "as the game left it");
    }

    private static void aFailureNeverReachesTheGamesTimer() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim good = FreeWalk.find(w, me);
        me.pause();
        // an end that throws: called on an object of another class
        FreeWalk.Aim bad = new FreeWalk.Aim(w, new Object(), good.moves, good.ending, good.timer);
        FreeWalk.on("run", bad);
        FreeWalk.look(bad);
        Thread.sleep(60L);
        eq(moves(w, me), 8, "the game's timer lives on, the being untouched");
        check(!FreeWalk.isOn(), "and it is off");
        w.beat.cancel();
        FreeWalk.on("run", good);
        try {
            FreeWalk.look(good);
            check(false, "a dead timer takes nothing");
        } catch (IllegalStateException expected) {
            check(true, "said to the caller, which is ourCast");
        }
        FreeWalk.off("run");
    }

    static final class TwoTimers {
        final Timer n;
        final Timer o = new Timer(true);
        int L;
        TwoTimers(World w) { n = w.beat; }
        void one() { L -= 8; }
    }

    static final class NoEnd {
        final Timer n;
        int L;
        NoEnd(World w) { n = w.beat; }
        void raise() { L += 8; }
        void less() { L -= 4; }
    }

    static final class TwoEnds {
        final Timer n;
        int L;
        TwoEnds(World w) { n = w.beat; }
        void one() { L -= 8; }
        void two() { L -= 8; }
    }

    static final class LongField {
        final Timer n;
        long L;
        LongField(World w) { n = w.beat; }
        void one() { L -= 8; }
    }

    private static void refused(Object world, Object me, String why) {
        try {
            FreeWalk.find(world, me);
            check(false, "taken: " + why);
        } catch (Memory.Unavailable u) {
            check(u.getMessage().contains(why), why + ": " + u.getMessage());
        }
    }

    private static void anotherShapeIsRefused() throws Exception {
        World w = new World();
        refused(w, null, "noplayer");
        refused(w, new NoEnd(w), "wasn't found");
        refused(w, new TwoEnds(w), "two methods");
        refused(w, new LongField(w), "fields moved");
        refused(w, new Object(), "fields moved");
        refused(w, new TwoTimers(w), "two timers");
        refused(new Object(), new Being(w), "isn't the world's");
        refused(w, new Being(new World()), "isn't the world's");
        eq(FreeWalk.find(w, new Being(w)).ending.getName(), "resume", "found by what it does, whatever its name");
    }

    // ---------------------------------------------------------------- whose it is

    private static void itBelongsToTheConnectionsThatAsked() throws Exception {
        World w = new World();
        FreeWalk.Aim aim = FreeWalk.find(w, new Being(w));
        Object one = new java.util.HashSet<String>();
        Object two = new java.util.HashSet<String>();         // equal to the first, and another connection
        FreeWalk.on(one, aim);
        FreeWalk.on(two, aim);
        FreeWalk.on(two, aim);
        eq(FreeWalk.off(one), "on", "another connection still wants it");
        eq(FreeWalk.off(two), "off", "the last one closed");
        eq(FreeWalk.off(two), "off", "a connection that never asked, or asked twice");
        check(!FreeWalk.isOn(), "off");
        FreeWalk.on(one, aim);
        FreeWalk.left();
        check(!FreeWalk.isOn(), "our character left the world");
        FreeWalk.on(two, aim);
        eq(FreeWalk.off(two), "off", "the one that asked before doesn't hold it on");
    }

    private static void theCommandsAreArmedAndTellWhatCameOfIt() {
        java.util.Set<String> mine = new java.util.HashSet<String>();
        boolean[] armed = {false};
        boolean[] guarded = {false};
        check(StateServer.handle("freewalk", armed, mine, guarded).startsWith("{\"ok\":true,\"on\":false,\"casts\":"),
                "the counts are read by anyone");
        eq(StateServer.handle("freewalk on", armed, mine, guarded), "refused: send 'arm' first", "it changes the game");
        armed[0] = true;
        check(StateServer.handle("freewalk on", armed, mine, guarded).startsWith("error: "), "no game: said, not thrown");
        eq(StateServer.handle("freewalk off", armed, mine, guarded), "off", "off when it never was on");
        check(StateServer.handle("freewalk 2000", armed, mine, guarded).startsWith("error: "), "nothing else is taken");
        check(!FreeWalk.isOn(), "and nothing is on");
    }

    // ---------------------------------------------------------------- the measures

    private static void castsOnTheMoveAreMeasured() {
        FreeWalk.Meter m = new FreeWalk.Meter();
        m.cast(500L);                                   // before any step: standing
        m.step(4, 10.0, 5.0, 1000L);
        m.step(4, 10.2, 5.0, 1050L);
        m.cast(1060L);
        m.step(4, 10.2, 5.0, 1065L);                   // a step already under way
        m.step(-1, 10.2, 5.0, 1070L);
        m.step(4, 10.2, 5.0, 1520L);                   // 450 ms later
        has(m, "\"casts\":2,\"moving\":1,\"stood\":1,\"stood_ms\":450", "held the whole pause");
        m.step(4, 10.4, 5.0, 2000L);
        m.cast(2010L);
        m.step(-1, 10.4, 5.0, 2015L);
        m.step(4, 10.4, 5.0, 2025L);                   // the pause ended early
        has(m, "\"casts\":3,\"moving\":2,\"stood\":2,\"stood_ms\":460", "held 10 ms");
        m.step(0, 10.6, 5.0, 3000L);                   // an attack key down stops the steps before the report
        m.cast(3040L);
        m.step(4, 10.6, 5.0, 3060L);
        has(m, "\"casts\":4,\"moving\":3,\"stood\":3,\"stood_ms\":520", "counted from the last step");
        m.step(4, 11.0, 5.0, 4000L);
        m.cast(4010L);
        m.step(4, 11.8, 5.0, 4200L);
        has(m, "\"casts\":5,\"moving\":4,\"stood\":4,\"stood_ms\":520", "a cast that never stopped us");
        m.cast(4210L);
        m.step(-1, 12.0, 5.0, 4215L);
        m.step(4, 12.0, 5.0, 9000L);                   // the walk was over: a fight on the spot in between
        has(m, "\"casts\":6,\"moving\":5,\"stood\":4,\"stood_ms\":520", "not the cast's doing");
        m.step(-1, 12.0, 5.0, 9100L);
        m.cast(9500L);
        has(m, "\"casts\":7,\"moving\":5", "a cast standing");
    }

    private static void has(FreeWalk.Meter m, String part, String what) {
        String s = m.json(false);
        check(s.contains(part), what + ": " + s);
    }

    /** `n` casts on the move whose next step the server takes back; the last answer. */
    private static boolean takenBack(FreeWalk.Meter m, int n, long from) {
        boolean enough = false;
        for (int i = 0; i < n; i++) {
            long t = from + 1000L * i;
            m.step(4, 10.0, 5.0, t);
            m.cast(t + 10L);
            m.ended(t + 20L);
            m.step(4, 10.8, 5.0, t + 200L);
            enough = m.put(10.0, 5.0, t + 300L);
        }
        return enough;
    }

    private static void theServersNoHoldsForEveryoneUntilTheNextLogin() throws Exception {
        World w = new World();
        FreeWalk.Aim aim = FreeWalk.find(w, new Being(w));
        FreeWalk.left();
        eq(FreeWalk.on("window", aim), "on", "the window's connection asked");
        eq(FreeWalk.on("run", aim), "on", "and a run's");
        long t = System.currentTimeMillis();
        for (int i = 0; i < FreeWalk.BACK_MOST; i++) {
            check(FreeWalk.isOn(), "on until then");
            FreeWalk.METER.step(4, 10.0, 5.0, t + 1000L * i);
            FreeWalk.METER.cast(t + 1000L * i + 10L);
            FreeWalk.METER.ended(t + 1000L * i + 20L);
            FreeWalk.METER.step(4, 10.8, 5.0, t + 1000L * i + 200L);
            FreeWalk.put(10.0, 5.0, t + 1000L * i + 300L);
        }
        check(!FreeWalk.isOn(), "off for both");
        eq(FreeWalk.on("window", aim), FreeWalk.REFUSED, "and not taken up again by either");
        eq(FreeWalk.off("run"), "off", "a run that ends changes nothing");
        eq(FreeWalk.on("run", aim), FreeWalk.REFUSED, "nor does the next one");
        FreeWalk.left();
        eq(FreeWalk.on("run", aim), "on", "another login may try again");
        FreeWalk.off("run");
    }

    /** Five tiles a second along x from 0 at time 0; a cast's report at 2000 and its pause ended at once; the
     *  server's answer a round trip later, to where it had us at the cast: a round trip before the report. */
    private static String answered(long roundTrip, double aside) {
        FreeWalk.Meter m = new FreeWalk.Meter();
        for (long t = 0L; t <= 2000L + roundTrip; t += 50L) {
            m.step(4, t * 0.005, 5.0, 10000L + t);
            if (t == 2000L) {
                m.cast(12001L);
                m.ended(12006L);
            }
        }
        m.put((2000L - roundTrip) * 0.005, 5.0 + aside, 12010L + roundTrip);
        return m.json(false);
    }

    private static void aFarPlayersStepsTakenBackCountToo() {
        for (long trip : new long[] {50L, 200L, 300L, 400L, 700L, 900L}) {
            String s = answered(trip, 0.0);
            check(s.contains("\"put\":1,\"back\":1"), "a server " + trip + " ms away: " + s);
            s = answered(trip, 2.0);
            check(s.contains("\"put\":1,\"back\":0"), "beside our way it isn't that, " + trip + " ms away: " + s);
        }
        check(answered(1200L, 0.0).contains("\"back\":0"), "an answer that late is about something else");
        FreeWalk.Meter m = new FreeWalk.Meter();            // round a corner: the way walked, not the straight line
        for (int i = 0; i <= 10; i++) m.step(4, 10.0 + 0.3 * i, 5.0, 1000L + 50L * i);
        m.cast(1501L);
        m.ended(1505L);
        for (int i = 1; i <= 10; i++) m.step(8, 13.0, 5.0 + 0.3 * i, 1500L + 50L * i);
        m.put(13.0, 5.0, 2010L);
        has(m, "\"put\":1,\"back\":1", "back to the corner");
        m.put(10.8, 7.2, 2020L);
        has(m, "\"put\":2,\"back\":1", "across it we never were");
    }

    private static void failingAgainAndAgainItIsLeftAlone() throws Exception {
        World w = new World();
        Being me = new Being(w);
        FreeWalk.Aim good = FreeWalk.find(w, me);
        FreeWalk.Aim bad = new FreeWalk.Aim(w, new Object(), good.moves, good.ending, good.timer);
        FreeWalk.afresh();
        for (int i = 0; i < 2 * FreeWalk.FAILS_MOST; i++) {
            eq(FreeWalk.on("run", good), "on", "a failure now and then is taken up again");
            if (i % 2 == 0) {
                me.pause();
                check(FreeWalk.end(good), "a pause ended in between");
            }
            fail(bad);
        }
        FreeWalk.afresh();
        for (int i = 0; i < FreeWalk.FAILS_MOST; i++) {
            eq(FreeWalk.on("run", good), "on", "asked again, " + i);
            fail(bad);
        }
        eq(FreeWalk.on("run", good), FreeWalk.FAILED, "enough of them in a row: no more");
        FreeWalk.left();
        eq(FreeWalk.on("run", good), FreeWalk.FAILED, "another login is the same game");
        FreeWalk.afresh();
    }

    private static void fail(FreeWalk.Aim bad) throws Exception {
        FreeWalk.look(bad);
        for (int i = 0; i < 100 && FreeWalk.isOn(); i++) Thread.sleep(10L);
        check(!FreeWalk.isOn(), "it failed, and is off");
    }

    /** A step made `after` ms after a cast's report whose pause we ended. */
    private static void stepAfterACast(long at, long after) {
        FreeWalk.METER.step(4, 10.0, 5.0, at);
        FreeWalk.METER.cast(at + 10L);
        FreeWalk.METER.ended(at + 15L);
        FreeWalk.METER.step(4, 10.2, 5.0, at + 10L + after);
    }

    private static void connectionsLostRightAfterSuchAStepEndIt() throws Exception {
        World w = new World();
        FreeWalk.Aim aim = FreeWalk.find(w, new Being(w));
        FreeWalk.afresh();
        long t = System.currentTimeMillis() + 100000L;      // (later than whatever the tests before left)
        for (int i = 0; i < 5; i++) {                       // none of these is the server's answer to a step
            FreeWalk.on("run", aim);
            stepAfterACast(t, 100L);
            FreeWalk.lost(t + 5000L, 50L);                  // long after it
            FreeWalk.lost(t + 300L, 20000L);                // a line that had died before
            stepAfterACast(t + 10000L, 600L);
            FreeWalk.lost(t + 10700L, 50L);                 // a step after the game's own pause
            check(FreeWalk.isOn(), "nothing against it");
            t += 100000L;
        }
        FreeWalk.off("run");
        stepAfterACast(t, 100L);
        FreeWalk.lost(t + 300L, 50L);                       // off: not our doing
        FreeWalk.on("run", aim);
        stepAfterACast(t + 10000L, 100L);
        FreeWalk.lost(t + 10300L, 50L);
        check(FreeWalk.isOn(), "one may be an accident");
        FreeWalk.left();
        for (int i = 0; i <= FreeWalk.LOST_AMONG; i++) FreeWalk.METER.ended(t + 20000L);
        eq(FreeWalk.on("run", aim), "on", "the next login asks again");
        t += 100000L;
        stepAfterACast(t, 100L);
        FreeWalk.lost(t + 300L, 50L);
        check(FreeWalk.isOn(), "another, an hour of fighting later, may be too");
        FreeWalk.left();
        FreeWalk.on("run", aim);
        stepAfterACast(t + 10000L, 100L);
        FreeWalk.lost(t + 10300L, 50L);
        check(!FreeWalk.isOn(), "again so soon it is no accident");
        FreeWalk.left();
        eq(FreeWalk.on("run", aim), FreeWalk.LOST, "refused after the next login too");
        FreeWalk.afresh();
    }

    /** The events of a netty handler, as the tap gets them. */
    interface Events {
        void channelRead(Object context, Object message);
        void channelInactive(Object context);
        void channelUnregistered(Object context);
        void close(Object context, Object promise);
    }

    private static void event(PipeTap tap, String name, Object... args) throws Throwable {
        for (java.lang.reflect.Method m : Events.class.getMethods()) {
            if (m.getName().equals(name)) tap.invoke(tap, m, args);
        }
    }

    private static final byte[] NOTHING = {99, 0, 0};       // a message of the game that means nothing to the agent

    /** A connection playing, with a step in a cast's pause just made. */
    private static PipeTap playing(FreeWalk.Aim aim) throws Exception {
        PipeTap tap = new PipeTap("test");
        try {
            event(tap, "channelRead", "context", NOTHING);
        } catch (Throwable t) {
            throw new AssertionError(t);
        }
        eq(FreeWalk.on("run", aim), "on", "asked for");
        stepAfterACast(System.currentTimeMillis() - 110L, 100L);
        return tap;
    }

    private static void onlyTheGamesOwnConnectionCounts() throws Exception {
        World w = new World();
        FreeWalk.Aim aim = FreeWalk.find(w, new Being(w));
        FreeWalk.afresh();
        Kicked.forget();
        try {
            PipeTap old = playing(aim);
            PipeTap voice = new PipeTap("voice");
            PipeTap now = playing(aim);
            event(voice, "channelRead", "context", "a datagram");
            event(voice, "channelInactive", "context");
            event(voice, "channelUnregistered", "context");
            event(old, "channelInactive", "context");
            event(old, "channelUnregistered", "context");
            check(FreeWalk.isOn(), "the voice socket and the connection before this one take nobody with them");
            event(now, "close", "context", "promise");
            event(now, "channelUnregistered", "context");
            check(!FreeWalk.isOn(), "logged out: our character is gone");
            for (int i = 0; i < 3; i++) {
                now = playing(aim);
                Kicked.inbound(new byte[] {1, Kicked.ELSEWHERE});
                event(now, "close", "context", "promise");
                event(now, "channelUnregistered", "context");
                Kicked.forget();
                check(!FreeWalk.isOn(), "the account was taken somewhere else");
            }
            now = playing(aim);
            event(now, "channelUnregistered", "context");       // (all we hear: game.o keeps channelInactive to itself)
            event(now, "channelInactive", "context");
            check(!FreeWalk.isOn(), "lost");
            now = playing(aim);                                 // taken once more, though it was lost after a step
            Kicked.inbound(new byte[] {1, -10});                // the server says it ends it, and the game closes
            event(now, "close", "context", "promise");
            event(now, "channelUnregistered", "context");
            Kicked.forget();
            eq(FreeWalk.on("run", aim), FreeWalk.LOST, "twice by the server: no more in this game");
        } catch (Error | Exception e) {
            throw e;
        } catch (Throwable t) {
            throw new AssertionError(t);
        }
        FreeWalk.afresh();
    }

    private static void onlyStepsTakenBackCountAsBack() {
        FreeWalk.Meter m = new FreeWalk.Meter();
        m.step(4, 10.0, 5.0, 1000L);
        m.put(9.0, 5.0, 1010L);
        has(m, "\"put\":1,\"back\":0", "no pause of ours before it");
        m.step(4, 10.0, 5.0, 1500L);
        m.cast(1510L);
        m.ended(1520L);
        m.step(4, 11.0, 5.0, 1700L);
        m.put(10.0, 5.0, 1800L);
        has(m, "\"put\":2,\"back\":1", "back to where the cast found us");
        m.step(4, 11.0, 5.0, 2000L);
        m.put(11.0, 5.0, 2010L);
        has(m, "\"put\":3,\"back\":1", "told where we are: nothing is taken back");
        m.step(4, 11.5, 5.0, 2100L);
        m.put(11.0, 17.0, 2110L);
        has(m, "\"put\":4,\"back\":1", "a blow, a leap or a door: elsewhere");
        m.step(4, 12.0, 5.0, 2300L);
        m.put(11.0, 5.0, 2900L);
        has(m, "\"put\":5,\"back\":1", "long after the pause we ended");

        // often enough, it is off for everyone until the next login; now and then, it isn't
        FreeWalk.Meter often = new FreeWalk.Meter();
        check(!takenBack(often, FreeWalk.BACK_MOST - 1, 10000L), "a few times are nothing");
        for (int i = 0; i < FreeWalk.BACK_AMONG; i++) often.ended(20000L + i);
        check(!takenBack(often, FreeWalk.BACK_MOST - 1, 30000L), "nor a few more, many pauses later");
        check(takenBack(often, 1, 40000L), "but that often in a row is the server's no");

        FreeWalk.Meter p = FreeWalk.METER;
        String before = p.json(false);
        unclefarmer.agent.World.inbound(new byte[] {38, 0, 0, 0});
        eq(p.json(false), before, "a message cut short is no position");
        unclefarmer.agent.World.inbound(new byte[] {38, 0, 0, 0, 9, 0, 0, 0x27, 0x10, 0, 0, 0x13, (byte) 0x88});
        check(!p.json(false).equals(before), "op 38 is counted");
    }
}
