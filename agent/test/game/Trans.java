package game;

/** Stands in for the game's own text lookup (game.Trans.b) in the agent's tests: Dialogs finds it by name. */
public final class Trans {

    private Trans() { }

    public static String b(String s) {
        return "中文".equals(s) ? "Chinese" : s;
    }
}
