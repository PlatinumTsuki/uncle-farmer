package unclefarmer.agent;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.lang.reflect.Field;
import java.security.ProtectionDomain;
import unclefarmer.agent.Bytecode.Attr;
import unclefarmer.agent.Bytecode.ClassFile;
import unclefarmer.agent.Bytecode.Member;

/**
 * `pfollow`: the game's follow key noted and left undone, so that the bot can walk it with the arrow keys.
 *
 * The game follows with one method, `a(boolean)` of the class that says "start following" and "stop
 * following": false for one press of the key (walk up to the target), true for two (follow it). To the
 * front of it this adds `if (PF_ON) { b = 0; PF_COUNT++; PF_LAST = arg; return; }`, with the three PF_
 * static fields in the same class, as SpeechSwitch does. `b` is the game's own field for whom it follows:
 * a follow already going when the key is held back would otherwise have no key left to end it.
 *
 * The key is held back for the connection that asked, and is the game's again as soon as that
 * connection closes, so a bot that was closed or crashed never leaves the player without it.
 */
final class PFollow implements ClassFileTransformer {

    // "start following", the game's own line (Chinese, so matched as UTF-8 bytes, not as ASCII)
    private static final byte[] STARTS = "\u542f\u52a8\u8ddf\u968f".getBytes(java.nio.charset.StandardCharsets.UTF_8);
    static final long MAX_WAIT_MS = 8000;                 // under the ten seconds the bot gives an answer
    private static final long NAP_MS = 20;
    private static volatile String name;                  // the class patched, once it has loaded
    private static volatile ClassLoader loader;
    /** The connection the key is held back for, null while the game has it. */
    private static Object owner;

    private PFollow() { }

    static void install(Instrumentation inst) {
        inst.addTransformer(new PFollow(), false);
    }

    @Override
    public byte[] transform(ClassLoader l, String cls, Class<?> beingRedefined, ProtectionDomain pd, byte[] bytes) {
        if (l == null || cls == null || beingRedefined != null || !cls.startsWith("game/")) return null;
        try {
            if (!holds(bytes, STARTS)) return null;
            byte[] out = patch(bytes);
            if (out == null) return null;
            found(cls.replace('/', '.'), l);
            Log.info("follow key: switch added to " + name);
            return out;
        } catch (Throwable t) {
            Log.error("follow key " + cls, t);
            return null;
        }
    }

    static void found(String cls, ClassLoader l) {
        name = cls;
        loader = l;
    }

    private static boolean holds(byte[] b, byte[] t) {
        outer:
        for (int i = 0; i + t.length <= b.length; i++) {
            for (int j = 0; j < t.length; j++) {
                if (b[i + j] != t[j]) continue outer;
            }
            return true;
        }
        return false;
    }

    static byte[] patch(byte[] in) throws IOException {
        ClassFile cf = new ClassFile(in);
        Member target = null;
        for (Member m : cf.methods) {
            if (cf.utf8(m.name).equals("a") && cf.utf8(m.desc).equals("(Z)V") && (m.access & 0x0008) == 0
                    && cf.code(m) != null) {
                target = m;
            }
        }
        if (target == null) return null;
        Attr code = cf.code(target);
        int followed = followed(cf, code.data);
        int on = field(cf, "PF_ON", "Z");
        int count = field(cf, "PF_COUNT", "I");
        int last = field(cf, "PF_LAST", "Z");
        // getstatic PF_ON; ifeq old start; b = 0; PF_COUNT++; PF_LAST = arg; return
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        if (followed != 0) {
            op(body, 0x2A);                                 // aload_0
            op(body, 0x03);                                 // iconst_0
            op(body, 0xB5, followed);                       // putfield b
        }
        op(body, 0xB2, count);                              // getstatic PF_COUNT
        op(body, 0x04);                                     // iconst_1
        op(body, 0x60);                                     // iadd
        op(body, 0xB3, count);                              // putstatic PF_COUNT
        op(body, 0x1B);                                     // iload_1
        op(body, 0xB3, last);                               // putstatic PF_LAST
        op(body, 0xB1);                                     // return
        // nops in front: the whole must be a multiple of four bytes (Bytecode.prefix)
        int nops = (4 - (6 + body.size()) % 4) % 4;
        ByteArrayOutputStream gate = new ByteArrayOutputStream();
        for (int i = 0; i < nops; i++) op(gate, 0x00);
        op(gate, 0xB2, on);                                 // getstatic PF_ON
        op(gate, 0x99, 3 + body.size());                    // ifeq: past the body, to the method's own start
        body.writeTo(gate);
        byte[] prefix = gate.toByteArray();
        code.data = Bytecode.prefix(cf, code.data, prefix, new int[] {prefix.length}, 2);
        return cf.write();
    }

    private static void op(ByteArrayOutputStream out, int opcode) {
        out.write(opcode);
    }

    private static void op(ByteArrayOutputStream out, int opcode, int operand) {
        out.write(opcode);
        out.write(operand >> 8);
        out.write(operand);
    }

    /** The constant pool's reference to the int of this class the method sets back to 0
     *  (`aload_0; iconst_0; putfield`): whom the game follows. 0 when it has no such line. */
    private static int followed(ClassFile cf, byte[] code) {
        int end = Bytecode.CODE_START + ((u2(code, 4) << 16) | u2(code, 6));
        for (int i = Bytecode.CODE_START; i + 5 <= end; i++) {
            if (code[i] == 0x2A && code[i + 1] == 0x03 && (code[i + 2] & 0xFF) == 0xB5 && ownInt(cf, u2(code, i + 3))) {
                return u2(code, i + 3);
            }
        }
        return 0;
    }

    /** True when the reference is an int field of the class itself. */
    private static boolean ownInt(ClassFile cf, int ref) {
        if (ref < 1 || ref > cf.pool.size()) return false;
        byte[] field = cf.pool.get(ref - 1);
        if (field == null || field[0] != 9) return false;
        byte[] of = cf.pool.get(u2(field, 1) - 1);
        byte[] mine = cf.pool.get(cf.thisClass - 1);
        byte[] nameAndType = cf.pool.get(u2(field, 3) - 1);
        return cf.utf8(u2(of, 1)).equals(cf.utf8(u2(mine, 1))) && cf.utf8(u2(nameAndType, 3)).equals("I");
    }

    private static int u2(byte[] b, int p) {
        return ((b[p] & 0xFF) << 8) | (b[p + 1] & 0xFF);
    }

    /** A public static volatile field added to the class; its reference in the constant pool. */
    private static int field(ClassFile cf, String fieldName, String desc) throws IOException {
        int n = cf.addUtf8(fieldName);
        int d = cf.addUtf8(desc);
        int nat = cf.add(12, new byte[] {(byte) (n >> 8), (byte) n, (byte) (d >> 8), (byte) d});
        int ref = cf.add(9, new byte[] {(byte) (cf.thisClass >> 8), (byte) cf.thisClass, (byte) (nat >> 8), (byte) nat});
        Member f = new Member();
        f.access = 0x0001 | 0x0008 | 0x0040;
        f.name = n;
        f.desc = d;
        cf.fields.add(f);
        return ref;
    }

    /** "on" or "off" set for this connection, null only read; then {"ok","on","count","two","moves"}:
     *  moves counts the player's own movement keys (Keys.watchPlayer). */
    static synchronized String command(String arg, Object connection) {
        String cls = name;
        ClassLoader l = loader;
        if (cls == null || l == null) return "{\"ok\":false,\"why\":\"the game's follow key wasn't found\"}";
        try {
            Class<?> c = Class.forName(cls, false, l);
            Field onField = c.getField("PF_ON");
            if (arg != null) {
                boolean on = arg.equals("on");
                owner = on ? connection : null;
                if (onField.getBoolean(null) != on) Log.info("follow key: " + (on ? "held back" : "the game's again"));
                onField.setBoolean(null, on);
                if (!on) Keys.watchPlayer(java.util.Collections.<String>emptyList());
            }
            return "{\"ok\":true,\"on\":" + onField.getBoolean(null) + ",\"count\":" + c.getField("PF_COUNT").getInt(null)
                    + ",\"two\":" + c.getField("PF_LAST").getBoolean(null) + ",\"moves\":" + Keys.playerMoves() + "}";
        } catch (Throwable t) {
            Log.error("follow key", t);
            return "{\"ok\":false,\"why\":\"" + t.getClass().getSimpleName() + "\"}";
        }
    }

    /** A connection closed: the key it held back is the game's again. */
    static synchronized void closed(Object connection) {
        if (owner != null && owner == connection) command("off", connection);
    }

    /** The state as soon as more presses than `after` were noted, or after ms (MAX_WAIT_MS at most). */
    static String await(long after, long ms) {
        long end = System.currentTimeMillis() + Math.max(0, Math.min(ms, MAX_WAIT_MS));
        try {
            String cls = name;
            ClassLoader l = loader;
            if (cls != null && l != null) {
                Field count = Class.forName(cls, false, l).getField("PF_COUNT");
                while (count.getInt(null) <= after && System.currentTimeMillis() < end) Thread.sleep(NAP_MS);
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (Throwable t) {
            Log.error("follow key", t);
        }
        return command(null, null);
    }
}
