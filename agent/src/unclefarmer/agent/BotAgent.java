package unclefarmer.agent;

import java.lang.instrument.Instrumentation;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * The agent shipped with Uncle Farmer -- the build other players get.
 *
 * It keeps the world model fed, answers the bot on loopback (StateServer, with its per-launch
 * secret) and puts its key presses on the game's own input queue (Keys). It lets several game clients
 * run at once (GamePorts) and names each window after its character (Titles). It does not dump classes,
 * log packets or write chat logs, and it carries none of the protocol-level actions: everything the
 * bot does is a key press, handled by the game the way it handles the keyboard.
 *
 * Attach with:  -javaagent:<Uncle Farmer>/agent/unclefarmer-agent.jar=<Uncle Farmer>/agent/run
 * Uncle Farmer adds and removes that line itself.
 */
public final class BotAgent {

    private BotAgent() { }

    public static void premain(String args, final Instrumentation inst) {
        // The log first, so that whatever fails after it leaves a line saying so.
        Path out = null;
        try {
            out = Agent.outputDir(args, "run");
            Files.createDirectories(out);
            Log.init(out);
            Log.info("Uncle Farmer agent attached  java=" + System.getProperty("java.version"));
        } catch (Throwable t) {
            out = null;       // nowhere to write: the game must still get what it needs from the patches below
        }
        // Each piece on its own: one that fails must not take the others with it (PrivateChat.init, last
        // of them, is what every chat command needs).
        step("game ports", new Runnable() {     // first: the game's main class loads right after premain
            @Override public void run() { GamePorts.install(inst); }
        });
        step("injected keys", new Runnable() {  // the same class: its check of keys other programs send
            @Override public void run() { InjectedKeys.install(inst); }
        });
        step("health", new Runnable() {
            @Override public void run() { Health.install(); }
        });
        step("speech switch", new Runnable() {
            @Override public void run() { SpeechSwitch.install(inst); }
        });
        step("voice player", new Runnable() {
            @Override public void run() { VoicePlayer.install(inst); }
        });
        step("follow key", new Runnable() {
            @Override public void run() { PFollow.install(inst); }
        });
        step("sound control", new Runnable() {
            @Override public void run() { SoundControl.install(inst); }
        });
        step("private chat", new Runnable() {
            @Override public void run() { PrivateChat.init(inst); }
        });
        if (out == null) return;
        final Path folder = out;
        // The game must start even if the agent is broken.
        step("game folder", new Runnable() {
            @Override public void run() { writeGameFolder(folder); }
        });
        step("hunter", new Runnable() {
            @Override public void run() { Agent.start(new ChannelHunter(inst)); }
        });
        step("keys", new Runnable() {
            @Override public void run() { Keys.start(); }
        });
        step("state server", new Runnable() {
            @Override public void run() { StateServer.start(); }
        });
        step("titles", new Runnable() {
            @Override public void run() { Titles.start(); }
        });
    }

    /** Runs one piece of the start-up; a failure is written to the log and the next piece still runs. */
    static boolean step(String what, Runnable piece) {
        try {
            piece.run();
            return true;
        } catch (Throwable t) {
            try {
                Log.error("premain " + what, t);
            } catch (Throwable ignored) { }
            return false;
        }
    }

    /** The game's own folder (its working folder: it opens config/, users/ and voice/ from there)
     *  beside the logs: in game_folder.txt (the last game started), so Uncle Farmer finds the game
     *  it is installed in even when its settings have no game folder, and in agent.<pid>.folder for
     *  this game alone (gone when it exits) - with several copies of the game, a character's
     *  phrases and key settings are in the copy it runs from. */
    static void writeGameFolder(Path out) {
        try {
            String folder = new java.io.File(System.getProperty("user.dir")).getAbsolutePath();
            byte[] bytes = folder.getBytes(Protocol.UTF8);
            Files.write(out.resolve("game_folder.txt"), bytes);
            String pid = java.lang.management.ManagementFactory.getRuntimeMXBean().getName().split("@")[0];
            Path mine = out.resolve("agent." + pid + ".folder");
            Files.write(mine, bytes);
            mine.toFile().deleteOnExit();
        } catch (Throwable t) {
            Log.error("game folder", t);
        }
    }
}
