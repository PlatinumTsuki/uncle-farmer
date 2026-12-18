package unclefarmer.agent;

import java.nio.charset.Charset;

/**
 * Byte-level rules of the Mist World protocol, shared by everything that reads messages.
 *
 * Every rule here was checked against captured traffic rather than assumed. See PROTOCOL.md.
 */
final class Protocol {

    static final Charset UTF8 = Charset.forName("UTF-8");

    /**
     * Top four bytes of System.currentTimeMillis() for this era. Movement messages embed an 8-byte
     * timestamp, and the fields before it are not a fixed size, so this is how the position is
     * located: find the timestamp, and the position is the four bytes after it.
     *
     * Derived from the clock rather than written down: a constant only matches for about 50 days
     * and then every position is silently dropped (the old 0x000001A0 stopped matching 2026-10-03).
     * Read from the clock at each message, not once at the start: a game left running across one
     * of those 50-day turns would otherwise lose every position from then on. A timestamp from
     * a few minutes either side of the turn still matches (PREFIX_SLACK_MS).
     */
    static final long PREFIX_SLACK_MS = 10L * 60L * 1000L;

    private static byte[] epochPrefix(long now) {
        return new byte[] {(byte) (now >>> 56), (byte) (now >>> 48), (byte) (now >>> 40), (byte) (now >>> 32)};
    }

    private Protocol() { }

    static int readInt(byte[] m, int off) {
        if (m == null || off < 0 || off + 4 > m.length) return 0;
        return ((m[off] & 0xFF) << 24) | ((m[off + 1] & 0xFF) << 16)
                | ((m[off + 2] & 0xFF) << 8) | (m[off + 3] & 0xFF);
    }

    static int readShort(byte[] m, int off) {
        if (m == null || off < 0 || off + 2 > m.length) return 0;
        return ((m[off] & 0xFF) << 8) | (m[off + 1] & 0xFF);
    }

    static boolean wordChar(byte b) {
        int u = b & 0xFF;
        return (u >= 'a' && u <= 'z') || (u >= 'A' && u <= 'Z') || (u >= '0' && u <= '9')
                || u == '_' || u == '-';
    }

    /** Real names are one run of word characters; anything else is a misread binary field. */
    static boolean plausibleName(String s) {
        if (s == null || s.length() < 3 || s.length() > 24) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (!Character.isLetterOrDigit(c) && c != '_' && c != '-') return false;
        }
        return true;
    }

    /** A being's model number (game.B.g) up to which the client reads its record as a player's. */
    static final int PLAYER_MODEL = 20;
    /** From here on the number is a thing on the ground: a piece of equipment, then any other item. */
    static final int EQUIPMENT_MODEL = 8192;
    static final int ITEM_MODEL = 16384;

    /** The model number of an op=32 record (what it is: a class, a species, an item's type). */
    static int model(byte[] m) {
        return (short) readShort(m, 5);
    }

    /** Where an op=32 record's text starts: the fields before it depend on what it is, as the client
     *  reads them (game.N.z, javap of 2026-12-02): our own record carries three more numbers, every
     *  other player's one, a monster's, an NPC's or a pet's none; things on the ground are shorter. */
    static int textOffset(byte[] m) {
        int model = model(m);
        if (model >= ITEM_MODEL) return 20;
        if (model >= EQUIPMENT_MODEL) return 16;
        if ((m[7] & 1) != 0) return 49;
        return model <= PLAYER_MODEL ? 41 : 37;
    }

    /** The name an op=32 record carries, as the server sent it: a being's is the first field of
     *  "name,title,equipment-set,", a thing's the whole text. Null when there is none. */
    static String sentName(byte[] m) {
        if (m == null || m.length < 8) return null;
        int off = textOffset(m);
        if (off >= m.length) return null;
        String text = new String(m, off, m.length - off, Names.GBK);
        int comma = model(m) < EQUIPMENT_MODEL ? text.indexOf(',') : -1;
        return Names.clean(comma < 0 ? text : text.substring(0, comma));
    }

    /** The same for the packet view, which takes only what looks like a name. */
    static String entityName(byte[] m) {
        String s = sentName(m);
        return s != null && Character.isLetter(s.charAt(0)) ? s : null;
    }

    /**
     * Byte offset of the current position in an op=36 or op=37 message: just past the embedded
     * timestamp. Some entities carry a 4-byte sequence counter before it and some do not, so the
     * position sits at offset 13 in one message and 17 in the next -- within the same opcode.
     * Reading at a fixed offset lands on the speed field and yields distances in the hundreds of
     * tiles.
     *
     * @return the offset, or -1 if no timestamp is present.
     */
    static int positionOffset(byte[] m) {
        return positionOffset(m, System.currentTimeMillis());
    }

    static int positionOffset(byte[] m, long now) {
        if (m == null) return -1;
        byte[][] prefixes = {epochPrefix(now), epochPrefix(now - PREFIX_SLACK_MS), epochPrefix(now + PREFIX_SLACK_MS)};
        int limit = Math.min(m.length - 4, 14);
        for (int i = 1; i < limit; i++) {
            for (byte[] p : prefixes) {
                if (m[i] == p[0] && m[i + 1] == p[1] && m[i + 2] == p[2] && m[i + 3] == p[3]) return i + 8;
            }
        }
        return -1;
    }

    /** op=6: "06 <2> <2> <1> <1> name", or a 7-byte form with no name, meaning the map was left. */
    static String mapName(byte[] m) {
        if (m == null || m.length <= 7) return null;
        String name = new String(m, 7, m.length - 7, UTF8).trim();
        return name.isEmpty() ? null : name;
    }

    /**
     * Position carried by an op=32 entity record, as raw 100-per-tile units, or null.
     *
     * This is where the entity was when the record was sent, which is what makes it useful: an
     * entity that is standing still never sends a movement message, so this is the only place its
     * position ever appears. Verified at offset 33 by matching against movement messages for the
     * same entity (the only offset that ever agrees).
     * A thing on the ground has fewer fields before it (textOffset).
     */
    static int[] entityPosition(byte[] m) {
        if (m == null || m.length < 7) return null;
        int model = model(m);
        int off = model >= ITEM_MODEL ? 14 : model >= EQUIPMENT_MODEL ? 10 : 33;
        if (m.length < off + 4) return null;
        return new int[]{readShort(m, off), readShort(m, off + 2)};
    }

    /** Inbound coordinates are 16-bit at 100 per tile; our own outbound ones 32-bit at 1000. */
    static double tiles100(int raw) {
        return raw / 100.0;
    }

    static double tiles1000(int raw) {
        return raw / 1000.0;
    }

    /**
     * One line from a connection: the bytes up to a line feed (a carriage return before it is
     * dropped), read as UTF-8; null at the end of the stream. A line longer than max bytes is an
     * IOException, so a peer that never ends one can't fill the game's memory. `in` should be
     * buffered: it is read a byte at a time.
     */
    static String readLine(java.io.InputStream in, int max) throws java.io.IOException {
        java.io.ByteArrayOutputStream line = new java.io.ByteArrayOutputStream(64);
        int b;
        while ((b = in.read()) != -1) {
            if (b == '\n') break;
            if (line.size() >= max) throw new java.io.IOException("line longer than " + max + " bytes");
            line.write(b);
        }
        if (b == -1 && line.size() == 0) return null;
        byte[] raw = line.toByteArray();
        int n = raw.length;
        if (n > 0 && raw[n - 1] == '\r') n--;
        return new String(raw, 0, n, UTF8);
    }

    /** The text as one line: a line feed or carriage return would split a reply in two, and every
     *  answer after it would be read as the one before. */
    static String oneLine(String s) {
        if (s == null || (s.indexOf('\n') < 0 && s.indexOf('\r') < 0)) return s;
        return s.replace("\r", "\\r").replace("\n", "\\n");
    }

    static String jsonEscape(String s) {
        if (s == null) return "";
        StringBuilder sb = new StringBuilder(s.length() + 8);
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"': sb.append("\\\""); break;
                case '\\': sb.append("\\\\"); break;
                case '\n': sb.append("\\n"); break;
                case '\r': sb.append("\\r"); break;
                case '\t': sb.append("\\t"); break;
                default:
                    if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                    else sb.append(c);
            }
        }
        return sb.toString();
    }
}
