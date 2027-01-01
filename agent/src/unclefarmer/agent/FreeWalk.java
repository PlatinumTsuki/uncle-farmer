package unclefarmer.agent;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.Set;
import java.util.Timer;
import java.util.TimerTask;

/**
 * Walking on after a cast: `freewalk on`.
 *
 * It is the client, not the server, that holds our character still after each of its casts (javap
 * 2026-12-30). IN op=41 makes a game.k, run every 50 ms on the world's own timer (game.i.a): its first
 * run calls ak.p() on the caster, which stops the walking tasks and raises the 8 of ak.L; its tenth
 * calls ak.q(), which takes the 8 off again and, when a walking key is still down (L is then 2), starts
 * the walk again the way that key says. So about 450 ms without a step, whatever the player holds.
 * While this is on, that same ak.q() is called for our own character as soon as the 8 is up. The tenth
 * run then finds nothing to end: ak.q() does nothing below 8. A pause raised twice (two casts at once
 * count in ak.Y) takes as many calls, so it is called until the 8 is gone.
 *
 * Why it can't leave a walk running twice, or one that doesn't stop: the walking keys (game.am), the
 * attack keys (game.j, G()), the steps (game.U, game.X), ak.p() and ak.q() all run on that one timer,
 * and so does the call made here, under the world's lock like the game's other callers. ak.q() starts
 * the walking tasks only when L is 2 once the 8 is off, and whatever raised a bit above 2 had cancelled
 * the old ones. A key let go during the pause left L at 8, so nothing starts; an attack key still down
 * leaves L at 6, and its release starts the walk, as after any press.
 *
 * What it costs: nothing at all when off, and nothing between two casts. A cast report of ours (which
 * the agent reads anyway) puts one small task on the game's timer; it reads one int field every
 * LOOK_MS until the pause is up, once or twice as a rule, and is gone.
 *
 * Nothing here goes by the obfuscated name of the method: it is the one method of our being with no
 * parameters that takes 8 off that field. When that, or the one timer, isn't what we find, the command
 * answers an error and the game stays as it is.
 *
 * It belongs to the connections that asked, as held keys do: it is off once the last of them closed
 * (Uncle Farmer closed, or crashed), and when our character leaves the world.
 *
 * No unchanged client makes a step in that pause, so the server may not take one: it then sets our
 * character back where it had it (IN op=38). BACK_MOST times within BACK_AMONG pauses, and it is off
 * for every connection, and refused until our character logs in again. Should it end the connection
 * instead (Losses), or should the call into the game keep failing, it is refused until the game is
 * started again.
 */
final class FreeWalk {

    /** The bit of ak.L that holds a character still after a cast. */
    static final int HELD = 8;
    /** The game raises it within moments of the report: looked for this often... */
    static final long LOOK_MS = 5L;
    /** ... this many times at most (300 ms). A pause that comes later runs its course. */
    static final int LOOKS = 60;
    /** Casts whose pauses run into each other each take a call; more than this many is no pause. */
    static final int CALLS = 8;
    /** Steps taken back by the server this often, among this many pauses ended: it won't have it. */
    static final int BACK_MOST = 5;
    static final int BACK_AMONG = 40;
    static final String REFUSED = "refused: the server puts our character back";
    /** Pauses ended within which a second lost connection is no accident: about an hour of fighting. */
    static final long LOST_AMONG = 4000L;
    static final String LOST = "refused: the connection was lost right after such steps";
    /** Failures in a row before this game is left alone: the bot asks again after each. */
    static final int FAILS_MOST = 3;
    static final String FAILED = "error: it failed " + FAILS_MOST + " times in a row";

    private static final Set<Object> ASKED = Collections.newSetFromMap(new IdentityHashMap<Object, Boolean>());
    private static final Losses LOSSES = new Losses(LOST_AMONG);
    private static volatile boolean on;
    /** What `on` answers instead of taking it, null while it may: REFUSED until our character leaves the
     *  world, LOST and FAILED for as long as this game runs. */
    private static volatile String no;
    private static volatile int fails;         // in a row (changed under ASKED's lock)
    private static volatile Aim aim;

    private FreeWalk() { }

    /** Our character, and how to end its pause. */
    static final class Aim {
        final Object world;
        final Object me;
        final Field moves;
        final Method ending;
        final Timer timer;

        Aim(Object world, Object me, Field moves, Method ending, Timer timer) {
            this.world = world;
            this.me = me;
            this.moves = moves;
            this.ending = ending;
            this.timer = timer;
        }
    }

    // ---------------------------------------------------------------- on and off

    /** `freewalk on`, for this connection: "on", or why not. */
    static String on(Object connection) {
        try {
            return on(connection, find(Memory.world(), Memory.selfObject()));
        } catch (Memory.Unavailable u) {
            return "error: " + u.getMessage();
        } catch (Throwable t) {
            Log.error("freewalk", t);
            return "error: " + Protocol.jsonEscape(String.valueOf(t));
        }
    }

    static String on(Object connection, Aim found) {
        synchronized (ASKED) {
            if (no != null) return no;
            ASKED.add(connection);
            aim = found;
            on = true;
        }
        return "on";
    }

    /** `freewalk off`, and a connection that closed: off, unless another one asked too. */
    static String off(Object connection) {
        synchronized (ASKED) {
            ASKED.remove(connection);
            if (ASKED.isEmpty()) stop();
        }
        return on ? "on" : "off";
    }

    /** Our character left the world (the connection is gone, another character comes): off for all, and
     *  whoever comes in may ask again. */
    static void left() {
        synchronized (ASKED) {
            drop();
            if (REFUSED.equals(no)) no = null;
            METER.countAfresh();
        }
    }

    /** IN op=38: the server set our own position. */
    static void put(double x, double y, long now) {
        if (!METER.put(x, y, now) || !on) return;
        refuse(REFUSED);
        Log.info("freewalk: off, the server puts our character back " + METER.json(false));
    }

    /** The connection was ended, by the server or by the line and not by the game (PipeTap); quiet: how long
     *  the server had said nothing by then. Before left(). */
    static void lost(long now, long quiet) {
        if (!on || quiet > Losses.QUIET_MS || !METER.justStepped(now)) return;
        boolean enough = LOSSES.again(METER.pausesEnded());
        if (enough) refuse(LOST);
        Log.info("freewalk: the connection was lost right after a step in a cast's pause"
                + (enough ? ", again: off until the game is started again" : ""));
    }

    private static void refuse(String why) {
        synchronized (ASKED) {
            no = why;
            drop();
        }
    }

    /** As in a game just started (the tests: they share one). */
    static void afresh() {
        synchronized (ASKED) {
            drop();
            no = null;
            fails = 0;
            LOSSES.forget();
        }
    }

    private static void drop() {
        ASKED.clear();
        stop();
    }

    private static void stop() {
        on = false;
        aim = null;
    }

    static boolean isOn() {
        return on;
    }

    // ---------------------------------------------------------------- the game's side

    /** What ends the pause of `me`, checked: throws Unavailable when the game isn't as expected. */
    static Aim find(Object world, Object me) throws Memory.Unavailable {
        if (me == null) throw new Memory.Unavailable("noplayer: our character isn't in the world");
        Aim had = aim;
        Class<?> c = me.getClass();
        boolean known = had != null && had.me.getClass() == c;
        Field moves = known ? had.moves : movesField(c);
        Method ending = known ? had.ending : ending(c, moves);
        // The game walks, casts and pauses on one timer: with two, a call from one could cross a step of the
        // other. (The world has a second one, game.Win.b, for other things.)
        Timer timer = theTimer(me);
        if (!holds(world, timer)) throw new Memory.Unavailable("fields moved: the walk's timer isn't the world's");
        return new Aim(world, me, moves, ending, timer);
    }

    private static Object value(Field f, Object o) throws Memory.Unavailable {
        try {
            f.setAccessible(true);
            return f.get(o);
        } catch (IllegalAccessException e) {
            throw new Memory.Unavailable("fields moved: " + f.getName());
        }
    }

    /** The timer of a being's steps: every Timer field it has holds the same one. */
    private static Timer theTimer(Object me) throws Memory.Unavailable {
        Object timer = null;
        for (Class<?> k = me.getClass(); k != null && k != Object.class; k = k.getSuperclass()) {
            for (Field f : k.getDeclaredFields()) {
                if (f.getType() != Timer.class) continue;
                Object t = value(f, me);
                if (t == null || (timer != null && t != timer)) {
                    throw new Memory.Unavailable("fields moved: our character walks on two timers");
                }
                timer = t;
            }
        }
        if (timer == null) throw new Memory.Unavailable("fields moved: the walk's timer wasn't found");
        return (Timer) timer;
    }

    private static boolean holds(Object world, Timer timer) throws Memory.Unavailable {
        for (Field f : world.getClass().getDeclaredFields()) {
            if (f.getType() == Timer.class && value(f, world) == timer) return true;
        }
        return false;
    }

    private static Field movesField(Class<?> being) throws Memory.Unavailable {
        try {
            Field f = being.getDeclaredField(Memory.E_MOVES);
            if (f.getType() == int.class) {
                f.setAccessible(true);
                return f;
            }
        } catch (NoSuchFieldException e) {
            // said below
        }
        throw new Memory.Unavailable("fields moved: " + being.getName() + "." + Memory.E_MOVES);
    }

    /** The one method "()V" of the being's class that takes HELD off the field: ak.q(). */
    private static Method ending(Class<?> being, Field moves) throws Memory.Unavailable {
        String name = null;
        try {
            Bytecode.ClassFile c = SoundWrites.read(being);
            for (Bytecode.Member m : c.methods) {
                if (!c.utf8(m.desc).equals("()V")) continue;
                Bytecode.Attr code = c.code(m);
                if (code == null || !takesOff(c, code.data, moves.getName(), HELD)) continue;
                if (name != null) throw new Memory.Unavailable("fields moved: two methods end the pause");
                name = c.utf8(m.name);
            }
            if (name != null) {
                Method found = being.getDeclaredMethod(name);
                found.setAccessible(true);
                return found;
            }
        } catch (Memory.Unavailable u) {
            throw u;
        } catch (Exception e) {
            throw new Memory.Unavailable("fields moved: " + e);
        }
        throw new Memory.Unavailable("fields moved: the end of the pause wasn't found");
    }

    /** `field -= n`, as javac writes it: getfield, bipush n, isub, putfield of the same field. */
    static boolean takesOff(Bytecode.ClassFile c, byte[] code, String field, int n) {
        for (int p = Bytecode.CODE_START; p + 9 <= code.length; p++) {
            if ((code[p] & 0xFF) != 0xB4 || code[p + 3] != 0x10 || code[p + 4] != n || code[p + 5] != 0x64
                    || (code[p + 6] & 0xFF) != 0xB5 || code[p + 7] != code[p + 1] || code[p + 8] != code[p + 2]) continue;
            int index = ((code[p + 1] & 0xFF) << 8) | (code[p + 2] & 0xFF);
            if (index < 1 || index > c.pool.size()) continue;
            byte[] ref = c.pool.get(index - 1);
            if (ref == null || ref[0] != 9) continue;
            String[] f = SoundWrites.ref(c, index);
            if (f[1].equals(field) && f[2].equals("I")) return true;
        }
        return false;
    }

    /** A cast of ours was just reported (World.combat, before the game reads the same message). */
    static void ourCast(long now) {
        METER.cast(now);
        if (!on) return;
        try {
            Aim a = aim;
            Object me = Memory.selfObject();
            if (a == null || me == null) return;
            if (a.me != me) aim = a = find(Memory.world(), me);       // a new map, a new being
            look(a);
        } catch (Throwable t) {
            failed("freewalk", t);
        }
    }

    static void look(Aim a) {
        a.timer.schedule(new Look(a), LOOK_MS, LOOK_MS);
    }

    /** Waits for the pause of one cast, on the game's timer, and ends it. */
    private static final class Look extends TimerTask {
        private final Aim a;
        private int left = LOOKS;

        Look(Aim a) {
            this.a = a;
        }

        @Override
        public void run() {
            try {
                if (!on || --left < 0) {
                    cancel();
                } else if (a.moves.getInt(a.me) >= HELD) {
                    cancel();
                    end(a);
                }
            } catch (Throwable t) {
                // never let out: a task that throws ends the game's timer, and the game with it
                cancel();
                failed("freewalk look", t);
            }
        }
    }

    /** End the pause as the game does; true when it is over. */
    static boolean end(Aim a) throws Exception {
        synchronized (a.world) {
            for (int i = 0; i < CALLS && a.moves.getInt(a.me) >= HELD; i++) a.ending.invoke(a.me);
            if (a.moves.getInt(a.me) >= HELD) return false;      // (a being the game has done with)
        }
        METER.ended(System.currentTimeMillis());
        if (fails != 0) {
            synchronized (ASKED) {
                fails = 0;
            }
        }
        return true;
    }

    /** Off. The bot sees it (mem self) and asks again, which is taken until it failed FAILS_MOST times with
     *  no pause ended in between. */
    private static void failed(String what, Throwable t) {
        synchronized (ASKED) {
            if (++fails >= FAILS_MOST) no = FAILED;
            drop();
        }
        Log.error(what, t);
    }

    // ---------------------------------------------------------------- what came of it

    static final Meter METER = new Meter();

    /**
     * How much our casts hold us, read off the messages alone, so it counts the same with the pause
     * skipped or not: `casts` of ours, `moving` how many while we were walking, `stood_ms` how long
     * those `stood` stopped our steps, `ended` the pauses ended early. `put` is how often the server set our position
     * itself (IN op=38), and `back` how many of those took back the steps made since a pause we ended:
     * to a place on the way we came (Trail), not where a blow, a leap or a door sends us.
     */
    static final class Meter {
        /** Steps go out every 50 ms: a cast this soon after one was made on the move. */
        static final long STEP_MS = 150L;
        /** A stop longer than this isn't the cast's: the walk was over. */
        static final long STOOD_MOST_MS = 2000L;
        /** The server's answer to a step made in the pause comes within this. */
        static final long BACK_MS = Trail.BACK_MS;
        static final double BACK_LEAST = 0.1;      // tiles from where we are: less changes nothing
        /** How long the game itself would hold us still after a cast's report. */
        static final long PAUSE_MS = 450L;

        private long casts, moving, stood, stoodMs, ended, put, back;
        private long endedFrom, backFrom;          // as they were when the count for BACK_MOST began
        private boolean stepping, waiting;
        private long stepAt, stoppedAt, castAt, endedAt;
        private long earlyAt;                      // the last step made in a pause we ended
        private double x, y;
        private final Trail trail = new Trail();

        /** OUT op=12: our own position; way is the direction of a step, 0 or -1 standing. */
        synchronized void step(int way, double toX, double toY, long now) {
            at(toX, toY, now);
            if (way > 0 && castAt != 0L && endedAt >= castAt && now - castAt <= PAUSE_MS) earlyAt = now;
            if (way <= 0) {
                if (stepping) stoppedAt = now;
                stepping = false;
                return;
            }
            if (waiting && !stepping) {
                long still = now - stoppedAt;
                if (still <= STOOD_MOST_MS) {
                    stood++;
                    stoodMs += still;
                }
                waiting = false;
            } else if (waiting && now - castAt > STEP_MS) {
                stood++;                 // the cast never stopped us
                waiting = false;
            }
            stepping = true;
            stepAt = now;
        }

        /** OUT op=11: where a path of our own took us (following, or an attack key on a target out of reach). */
        synchronized void at(double toX, double toY, long now) {
            x = toX;
            y = toY;
            trail.add(toX, toY, now);
        }

        synchronized long pausesEnded() {
            return ended;
        }

        /** A step in a pause we ended went out so lately that whatever the server does now may be its answer. */
        synchronized boolean justStepped(long now) {
            return earlyAt != 0L && now - earlyAt <= BACK_MS;
        }

        synchronized void cast(long now) {
            casts++;
            castAt = now;
            waiting = stepAt != 0L && now - (stepping ? stepAt : stoppedAt) <= STEP_MS;
            if (waiting) moving++;
        }

        synchronized void ended(long now) {
            ended++;
            endedAt = now;
            if (ended - endedFrom >= BACK_AMONG) countAfresh();
        }

        synchronized void countAfresh() {
            endedFrom = ended;
            backFrom = back;
        }

        /** True when the server has now taken our steps back too often. */
        synchronized boolean put(double toX, double toY, long now) {
            put++;
            boolean taken = endedAt != 0L && now - endedAt <= BACK_MS && Math.hypot(toX - x, toY - y) >= BACK_LEAST
                    && trail.near(toX, toY, now);
            if (taken) back++;
            at(toX, toY, now);
            return taken && back - backFrom >= BACK_MOST;
        }

        synchronized String json(boolean on) {
            return "{\"ok\":true,\"on\":" + on + ",\"casts\":" + casts + ",\"moving\":" + moving + ",\"stood\":" + stood
                    + ",\"stood_ms\":" + stoodMs + ",\"ended\":" + ended + ",\"put\":" + put + ",\"back\":" + back + "}";
        }
    }
}
