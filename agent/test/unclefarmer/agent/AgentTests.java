package unclefarmer.agent;

import java.io.File;
import java.nio.file.Files;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * The agent's own checks, without the game: the byte rules, the own-HP answers, the chat queue's
 * parts and the command replies. Plain Java (the agent is built with javac alone, no JUnit):
 * run by agent/java_tests.py, which check.py runs whenever a JDK is installed.
 *
 * Everything that needs the game's classes (the world object, the speech patch) stays a live test.
 */
public final class AgentTests {

    private static int run;
    private static int failed;

    private AgentTests() { }

    public static void main(String[] args) throws Exception {
        Map<String, String> contract = contract(args.length > 0 ? args[0] : "agent/test/contract.txt");

        protocolReadsNumbersAndNeverPastTheEnd();
        protocolEscapesJson();
        protocolReadsMapAndEntityNames();
        protocolFindsThePositionAfterTheTimestamp();
        positionsSurviveTheClocksFiftyDayTurn();
        numbersStayJsonInACommaDecimalLocale();
        aTapLeavesAKeyAnotherConnectionHolds();
        theGuardForgetsWhatThePlayerHoldsWhenItComesOn();
        theGuardGivesBackWhatThePlayerHoldsWhenItGoesOff();
        aRefusedGuardLeavesTheCountOfRunsAlone();
        theGameFolderIsWrittenForTheApp();
        vitalsCreditOnlyTheAnswerToOurOwnRequest(contract);
        vitalsForIdZeroAreThePets();
        aPriestsPointsRequestIsAnsweredToo();
        theAmiabilityIsTheThirdFieldForEveryClass();
        askPacketIsTheOwnHpKeysRequest(contract);
        usePacketIsTheUseKeysRequest(contract);
        aSheetWeAskedForIsReadAndKeptFromTheGame(contract);
        theExperienceCardIsReadAndToggledOnlyFromAFreshSheet();
        everyCastSaysWhomItStruck(contract);
        aLoginWaitsForTheGamesSignInScreen(contract);
        aTickToZeroIsADeath();
        theShortFormIsADeath();
        onlyTheFirstSectionOfACastSaysWhoDied();
        anAreaCastKeepsEveryResultRow();
        anAreaCastKeepsEveryStruckTarget();
        aCastKeepsNoMoreRowsThanTheLimit();
        theServersOwnNamesAreKept();
        onlyPlayersAreLearntForPrivateMessages();
        whoSaysSomethingIsLearnt();
        aNameBelongsToTheLastPlayerSeenWithIt();
        anotherServersNamesAreForgotten();
        aChannelThatRefusesTheTapIsTriedLessOften();
        theFriendsListNamesOfflineFriends();
        aNameColourIsTheOneTheGameSays();
        whatLiesOnTheGroundIsReadLikeItsBagRow();
        ourSpeedAndWalkAreRead();
        theMenusTheClientDropsAreTold();
        theConnectionIsLookedForWhereItIsKept();
        aClosedConnectionMeansOurCharacterIsGone();
        theServersReasonForEndingTheConnectionIsKept();
        theServersSilenceIsMeasured();
        theServerIsAskedForBeforeTheGameConnects();
        aReconnectStartsFromTheSignInFormAndAlone();
        theDungeonReportIsReadAsTheGameReadsIt();
        professionRanksAreKeptFromTheLoginList();
        corpseSkillsTakeOnlyAFreshCorpseInReach();
        aCorpseCastIsHeldLikeTheKeyAndAlwaysLetGo();
        theAttackKeyMethodIsFoundByItsShape();
        aSlotPressIsLetGoLikeAKey();
        chatQueueCutsLongTextAtSpaces();
        equipmentIsThrownAsTheGameThrowsIt();
        directShardPacketUsesTheVerifiedLayout();
        directTeamTransferNeedsTheLeadersOwnRoster();
        commandsAnswerWithoutTheGame();
        theStateServerListensOnLoopbackOnly();
        theLoggedShopAndMarketMenusAreRecognised();
        aVerifiedIndexIsChosenOnlyForItsItem();
        aChangedOrUnexpectedMenuIsRefused();
        theMenuReplyIsTheContracts(contract);
        aMenuEntryIsChosenOnlyInTheMenuItWasReadFrom();
        detailsAreAskedOnlyForAMarketLotInTheMenuItWasReadFrom();
        voiceFramesAndNames();
        voiceMessagesArriveWithTheirName();
        aChatSendersIdNeverJoinsTheirName();
        voiceIsCleanedAndCutIntoMessages();
        theVoicePlayerOpensEachMessageAtItsOwnRate();
        theVoicePlayerSkipsAHalfReadFile();
        theVoiceFixCanBeSwitchedOff();
        theVoicePlayerRateFixMatchesTheGamesCode();
        theSpeechSwitchStillSilences();
        theReadersCancelCanBeHeldBack();
        theFollowKeyIsHeldBackForOneConnection();
        thePlayersOwnMovementKeysAreCounted();
        keysFromOtherProgramsCountUntilSwitchedOff();
        theSavedServerKeepsThePlayersRoute();
        HardeningTests.run();
        SoundTests.run();
        LinkTests.run();
        FreeWalkTests.run();

        System.out.println("agent tests: " + (run - failed) + " of " + run + " passed");
        if (failed > 0) System.exit(1);
    }

    /** A Server row entry as the game's list holds it (a = id, c = label). */
    static final class ServerRow {
        final Integer a;
        final String c;

        ServerRow(int a, String c) {
            this.a = a;
            this.c = c;
        }
    }

    private static void theSavedServerKeepsThePlayersRoute() {
        // the game's list as read live (2026-11-26): every route has a row per server
        List<ServerRow> rows = java.util.Arrays.asList(
                new ServerRow(3, "1 (Tokyo Relay-A)"), new ServerRow(4, "2: Journey Of Landscapes (Tokyo Relay-A)"),
                new ServerRow(9, "1 (Frankfurt Relay)"), new ServerRow(10, "2: Journey Of Landscapes (Frankfurt Relay)"),
                new ServerRow(13, " 1 (Singapore-A Relay)"), new ServerRow(14, " 2: Journey Of Landscapes (Singapore-A Relay)"),
                new ServerRow(1, "1 (Direct Connection )"), new ServerRow(2, "2: Journey Of Landscapes (Direct Connection )"));
        check(((ServerRow) AutomaticLogin.routeFor(rows, 9, 1)).a == 9, "the relay up is kept for its server");
        check(((ServerRow) AutomaticLogin.routeFor(rows, 9, 2)).a == 10, "the other server on the same relay");
        check(((ServerRow) AutomaticLogin.routeFor(rows, 13, 2)).a == 14, "a label with a space first");
        check(((ServerRow) AutomaticLogin.routeFor(rows, 2, 1)).a == 1, "the direct connection stays direct");
        check(((ServerRow) AutomaticLogin.routeFor(rows, 99, 2)).a == 2, "no row up: the server's own id");
        check(AutomaticLogin.serverNumber("2: Journey Of Landscapes (Tokyo Relay-A)") == 2, "the number of a label");
        check(AutomaticLogin.serverNumber("Journey") == -1 && AutomaticLogin.serverNumber(null) == -1, "no number");
    }

    // ---------------------------------------------------------------- protocol
    private static void directTeamTransferNeedsTheLeadersOwnRoster() throws Exception {
        Menus.Menu roster = new Menus.Menu();
        roster.rows.add(java.util.Arrays.asList(new Menus.Entry(8192, new String[] {"Hero;10", "leader"}, new int[] {10})));
        Menus.Entry bob = new Menus.Entry(8192, new String[] {"Bob;20"}, new int[] {20});
        Menus.Entry transfer = new Menus.Entry(14, new String[] {"Transfer team leader"}, new int[] {1, 9, 20});
        roster.rows.add(java.util.Arrays.asList(bob, transfer));
        TeamHandoff.Proof proof = TeamHandoff.proof(roster, 10);
        check(proof != null && proof.commands.containsKey(20) && !proof.commands.containsKey(10),
                "certify only another member's actual transfer entry");
        Object world = new Object(), connection = new Object();
        java.lang.reflect.Method sender = AgentTests.class.getMethod("recordHandoff", int.class, int.class, int[].class);
        TeamHandoff.remember(world, connection, 10, 456, 17, sender, proof);
        check(TeamHandoff.send(30, world, connection, 10).startsWith("refused"), "refuse an unknown member");
        check(TeamHandoff.send(20, world, new Object(), 10).startsWith("refused"), "refuse a different connection");
        TeamHandoff.chat(46, "Bob", "Bob has become the team leader");
        eq(TeamHandoff.send(20, world, connection, 10), "sent", "verified owner calls the sender");
        eq(handoff, "456,17,[1, 9, 20]", "preserve the observed envelope and command");
        TeamHandoff.chat(46, "", "Bob has become the team leader");
        check(TeamHandoff.send(20, world, connection, 10).startsWith("refused"), "new leader revokes authority");
        TeamHandoff.chat(46, "", "Hero has become the team leader");
        check(TeamHandoff.send(20, world, connection, 10).equals("sent"), "authority can return within the same roster");
        TeamHandoff.chat(46, "", "Carol joined the team");
        check(TeamHandoff.send(20, world, connection, 10).startsWith("refused"), "membership invalidates the roster");
        check(TeamHandoff.proof(roster, 20) == null, "a follower cannot certify a transfer");
        roster.rows.set(1, java.util.Arrays.asList(bob,
                new Menus.Entry(14, new String[] {"Transfer team leader"}, new int[] {1, 8, 20})));
        check(TeamHandoff.proof(roster, 10) == null, "refuse a row with the remove-member action");
        roster.rows.set(1, java.util.Arrays.asList(bob,
                new Menus.Entry(14, new String[] {"Transfer team leader"}, new int[] {1, 9, 30})));
        check(TeamHandoff.proof(roster, 10) == null, "refuse a transfer for another row's player");
    }

    private static String handoff;

    public static void recordHandoff(int dialog, int kind, int[] command) {
        handoff = dialog + "," + kind + "," + java.util.Arrays.toString(command);
    }

    private static void protocolReadsNumbersAndNeverPastTheEnd() {
        byte[] m = {0x00, 0x12, (byte) 0xD6, (byte) 0x87, 0x7F};
        eq(Protocol.readInt(m, 0), 1234567, "readInt big-endian");
        eq(Protocol.readShort(m, 1), 0x12D6, "readShort big-endian");
        eq(Protocol.readInt(m, 2), 0, "readInt past the end is 0");
        eq(Protocol.readInt(m, -1), 0, "readInt before the start is 0");
        eq(Protocol.readShort(m, 4), 0, "readShort past the end is 0");
        eq(Protocol.readInt(null, 0), 0, "readInt of nothing is 0");
    }

    private static void protocolEscapesJson() {
        eq(Protocol.jsonEscape("a\"b\\c\nd\te\u0001"), "a\\\"b\\\\c\\nd\\te\\u0001", "jsonEscape");
        eq(Protocol.jsonEscape(null), "", "jsonEscape of null");
    }

    private static void protocolReadsMapAndEntityNames() {
        byte[] map = concat(new byte[] {6, 0, 1, 0, 2, 0, 0}, "Wolf Prairie".getBytes(Protocol.UTF8));
        eq(Protocol.mapName(map), "Wolf Prairie", "mapName");
        eq(Protocol.mapName(new byte[] {6, 0, 1, 0, 2, 0, 0}), null, "a 7-byte op=6 means the map was left");

        // op=32: where the name starts goes by what it is, as the client reads it (game.N.z)
        eq(Protocol.entityName(appears(5, 3, 0, "Hero,Knight,,")), "Hero", "a player's name at 41");
        eq(Protocol.entityName(appears(5, 3, 1, "Hero,Knight,,")), "Hero", "our own at 49");
        eq(Protocol.entityName(appears(-5, 610, 0, "Wolf")), "Wolf", "a monster's name at 37");
        eq(Protocol.entityName(appears(77, 610, 0, "Frog>><< Toad||| belongs to Hero")), "Frog Toad belongs to Hero",
                "a pet's at 37 too, though its id is positive: four letters were cut off before");
        eq(Protocol.entityName(appears(-5, 9001, 0, "Saviour ring, left")), "Saviour ring, left", "equipment on the ground at 16");
        eq(Protocol.entityName(appears(-5, 20385, 0, "Level 1 Ruby Shard")), "Level 1 Ruby Shard", "another item at 20");
        eq(Protocol.entityName(new byte[20]), null, "a record too short has no name");
        int[] at = Protocol.entityPosition(appears(-5, 20385, 0, "Level 1 Ruby Shard"));
        check(at != null && at[0] == 12300 && at[1] == 4500, "a thing on the ground has its place earlier");
        at = Protocol.entityPosition(appears(-5, 610, 0, "Wolf"));
        check(at != null && at[0] == 12300 && at[1] == 4500, "a monster's at 33");
    }

    /** IN op=32 as the client reads it (game.N.z, javap of 2026-12-02), standing at 123,45. */
    static byte[] appears(int id, int model, int flags, String name) {
        byte[] text = name.getBytes(Names.GBK);
        java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(64 + text.length);
        b.put((byte) 32).putInt(id).putShort((short) model);
        if (model >= 16384) {
            b.putInt(3).put((byte) 1).put((byte) ' ').put((byte) ' ');              // count, bound, its measure word
            b.putShort((short) 12300).putShort((short) 4500).putShort((short) 0);   // place, sound
        } else if (model >= 8192) {
            b.put((byte) 1).put((byte) 4).put((byte) 0);                            // bound, quality, enhancement
            b.putShort((short) 12300).putShort((short) 4500).putShort((short) 0);
        } else {
            b.put((byte) flags).putInt(900).putInt(1000).put((byte) 0).putShort((short) 0).putShort((short) 0);
            b.put((byte) 0).putInt(0).putShort((short) -2).putShort((short) 0).putShort((short) 0).put((byte) 0);
            b.putShort((short) 12300).putShort((short) 4500);
            if ((flags & 1) != 0) b.putInt(7).putInt(8).putInt(5830);               // our own: two tokens, the speed
            else if (model <= 20) b.putInt(99);                                     // another player's sequence
        }
        b.put(text);
        return java.util.Arrays.copyOf(b.array(), b.position());
    }

    /** The client keeps only its language pack's word for a being; what the server sent is kept here. */
    private static void theServersOwnNamesAreKept() throws Exception {
        Names.forget();
        World.inbound(appears(-40, 312, 0, "Shard Marketplace"));
        eq(Names.other(-40, "Shard Broker"), "Shard Marketplace", "the pack shows another word");
        eq(Names.other(-40, "Shard Marketplace "), null, "the same word: nothing to add");
        eq(Names.other(-41, "Wolf"), null, "nothing known");
        World.inbound(appears(-40, 610, 0, "Wolf"));
        eq(Names.other(-40, "Lobo"), "Wolf", "the number given to another being");
        World.inbound(appears(-42, 700, 0, "\u5168\u65e0\u58f0"));
        eq(Names.other(-42, "Silent"), "\u5168\u65e0\u58f0", "a Chinese name, as the client decodes it");
        World.inbound(appears(5, 3, 0, "Hero,Knight,,"));
        eq(Names.other(5, "Hero"), null, "a player's name without the title");

        // op=34: HP (1, four bytes), the side (15, two), the colour (23, one), then a new name (31)
        World.inbound(concat(new byte[] {34, -1, -1, -1, (byte) -40, 1, 0, 0, 0, 9, 15, -1, -2, 23, 4, 31},
                "Grey Wolf".getBytes(Names.GBK)));
        eq(Names.other(-40, "Lobo"), "Grey Wolf", "renamed after other changes");
        World.inbound(new byte[] {34, -1, -1, -1, (byte) -40, 1, 0, 0});
        World.inbound(new byte[] {34, -1, -1, -1, (byte) -40, 31});
        eq(Names.other(-40, "Lobo"), "Grey Wolf", "a message cut short changes nothing");

        World.inbound(new byte[] {33, -1, -1, -1, (byte) -40, 0, 0, -1, -1, -1, (byte) -42, 0, 5});
        check(Names.other(-40, "x") == null && Names.other(-42, "x") == null, "both gone");
        World.inbound(appears(-40, 610, 0, "Wolf"));
        World.inbound(new byte[] {6, 0, 1, 0, 2, 0, 0});
        eq(Names.other(-40, "Lobo"), null, "another map: every number means something else");
    }

    private static String learntAfter(long after) {
        String s = PrivateChat.players(after);
        return s.substring(s.indexOf("\"players\":"));
    }

    private static long learntSoFar() {
        String s = PrivateChat.players(Long.MAX_VALUE);
        return Long.parseLong(s.substring(s.indexOf("\"last\":") + 7, s.indexOf(",\"server\"")));
    }

    private static void whoSaysSomethingIsLearnt() {
        long n = learntSoFar();
        GameChat.inbound(chatLine(0, 9101, "Talker", "hello"));
        GameChat.inbound(chatLine(15, 9102, "Roomer", "salut"));             // a room's id before the sender's
        GameChat.inbound(chatLine(0, 9101, "Talker", "again"));
        eq(learntAfter(n), "\"players\":[[9101,\"Talker\"],[9102,\"Roomer\"]]}", "each once, in order");
        eq(PrivateChat.idOf("talker"), "9101", "and can be written to");
        GameChat.inbound(concat(chatLine(12 + Voice.FLAG, 9103, "Speaker", VOICE_NAME), new byte[] {1, 2, 10, 10}));
        eq(PrivateChat.idOf("Speaker"), "9103", "a voice line too");
        n = learntSoFar();
        GameChat.inbound(chatLine(33, 9104, "Looter", "a gem"));             // a broadcast, not a player's line
        GameChat.inbound(chatLine(0, 0, "Nobody", "x"));
        GameChat.inbound(chatLine(0, -5, "Wolf", "x"));
        GameChat.inbound(chatLine(0, 9105, "", "the server says"));
        eq(learntAfter(n), "\"players\":[]}", "nothing that isn't a player's");
        PrivateChat.outbound(concat(new byte[] {25, 11, 0, 0, 0x23, (byte) 0x8D}, "hi".getBytes(Protocol.UTF8)));
        check(PrivateChat.since(0).contains("\"id\":9101,\"name\":\"Talker\",\"text\":\"hi\",\"mine\":true"),
                "a first message to someone only heard has their name");
    }

    private static void aNameBelongsToTheLastPlayerSeenWithIt() {
        long n = learntSoFar();
        PrivateChat.learn(9201, "Oldname");
        PrivateChat.learn(9201, "Newname");
        eq(PrivateChat.idOf("Oldname"), "0", "a changed name is gone");
        PrivateChat.learn(9202, "Newname");
        eq(PrivateChat.idOf("Newname"), "9202", "taken by another player");
        eq(learntAfter(n), "\"players\":[[9202,\"Newname\"]]}", "the first one has no name now");
        PrivateChat.learn(9203, "NEWNAME");
        eq(PrivateChat.idOf("Newname"), "9202", "the same letters before another case");
        eq(PrivateChat.idOf("newname"), "9203", "else the last one learnt");
        PrivateChat.learn(9204, "Bad\uFFFDname");
        eq(PrivateChat.idOf("Bad\uFFFDname"), "0", "unreadable text is no name");
    }

    /** A menu entry as the server sends it: flags, command, seven to nine fields left empty, the options. */
    static String entry(String cmd, String option) {
        return "8\r" + cmd + "\r\r\r\r\r\r\r\r\r\r" + option;
    }

    /** The friends list in UTF-8 (mode 8) or GBK. */
    static byte[] friendsList(boolean utf8, String... entries) {
        StringBuilder text = new StringBuilder();
        for (String e : entries) text.append(text.length() == 0 ? "" : "\n").append(e);
        byte[] t = text.toString().getBytes(utf8 ? Protocol.UTF8 : Names.GBK);
        return concat(new byte[] {62, 0, 0, (byte) (utf8 ? 8 : 0), 0, 0, 0, 0, 1, 19}, t);
    }

    private static void theFriendsListNamesOfflineFriends() {
        long n = learntSoFar();
        World.inbound(friendsList(true, entry("32,10,9401,0", "Offliner; Priest; female ; level 100"),
                entry("32,10,9402,0", "|||Marked|||; Elf; male ; level 96") + "==" + entry("32,10,9403,0", "Beside; Orc; male ; level 4")));
        World.inbound(friendsList(false, entry("32,10,9404,0", "Gbked; Mage; male ; level 71")));
        eq(learntAfter(n), "\"players\":[[9401,\"Offliner\"],[9402,\"Marked\"],[9403,\"Beside\"],[9404,\"Gbked\"]]}", "each friend");
        eq(PrivateChat.idOf("offliner"), "9401", "and can be written to");
        n = learntSoFar();
        World.inbound(friendsList(true, entry("1,9405,0", "Potion; unit price 60"), entry("32,10,x,0", "Broken; Elf"),
                entry("32,10,-5,0", "Negative; Elf"), entry("32,10,9406", "Short; Elf"), entry("32,10,9407,0", "two words; Elf"),
                entry("32,10,9408,0", ""), "8\r32,10,9409,0", "", "=="));
        World.inbound(new byte[] {62, 0, 0, 8, 0, 0, 0, 0, 1, 19});
        eq(learntAfter(n), "\"players\":[]}", "nothing that isn't a friend's entry");
    }

    private static void aChannelThatRefusesTheTapIsTriedLessOften() {
        ChannelHunter.Tries t = new ChannelHunter.Tries();
        Object refusing = new Object();
        long now = 1000000L;
        for (int i = 0; i < ChannelHunter.Tries.AT_ONCE; i++) {
            check(t.due(refusing, now), "a pipeline still being built: at the next look");
            t.failed(refusing, now);
            now += 50;
        }
        check(!t.due(refusing, now), "then not at every look");
        check(t.due(new Object(), now), "another connection isn't held back");
        check(t.due(refusing, now + ChannelHunter.Tries.THEN_EVERY_MS), "but never given up");
        t.failed(refusing, now + ChannelHunter.Tries.THEN_EVERY_MS);
        check(!t.due(refusing, now + ChannelHunter.Tries.THEN_EVERY_MS + 50), "and waited for again");
        t.forgetClosed();
        check(t.due(refusing, now), "a closed one is forgotten");
    }

    private static void anotherServersNamesAreForgotten() {
        PrivateChat.onServer(1);
        PrivateChat.learn(9301, "Local");
        PrivateChat.onServer(-1);
        PrivateChat.onServer(1);
        eq(PrivateChat.idOf("Local"), "9301", "the same server, or one that can't be read just now");
        check(PrivateChat.players(0).contains("\"server\":1,"), "which server they are from");
        PrivateChat.onServer(2);
        eq(PrivateChat.idOf("Local"), "0", "another server's ids are other players");
        check(PrivateChat.players(0).endsWith("\"server\":2,\"players\":[]}"), "nothing left of the first");
    }

    /** A pet's id is positive like a player's: its name must not become someone to write to. */
    private static void onlyPlayersAreLearntForPrivateMessages() {
        World.inbound(appears(9001, 610, 0, "Frog>><< Toadstool||| belongs to Writer"));
        eq(PrivateChat.idOf("Frog Toadstool belongs to Writer"), "0", "a pet");
        World.inbound(appears(9003, 610, 0, "Fuser,Knight,,"));
        eq(PrivateChat.idOf("Fuser"), "9003", "a player who looks like a beast");
        World.inbound(appears(9002, 4, 0, "Writer,,"));
        eq(PrivateChat.idOf("Writer"), "9002", "a player");
    }

    private static void aNameColourIsTheOneTheGameSays() {
        eq(Memory.nameColor(0), null, "none");
        eq(Memory.nameColor(4), "black", "4");
        eq(Memory.nameColor(8), "red", "8");
        eq(Memory.nameColor(16), "yellow", "16");
        eq(Memory.nameColor(4 + 8 + 16), "black", "the game says the first");
        eq(Memory.nameColor(1 + 2), null, "other bits");
    }

    /** The fields of the game's beings and things, by its own names and types. */
    static class Being {
        int e;
        int f;
        short g;
        String h;
        int i = 12300;
        int j = 4500;
    }

    static final class Living extends Being {
        int r = 900;
        int s = 1000;
        int v = 77;
        int w = 8;
        short A;
    }

    /** game.I: r is when it expires, a long - no HP. */
    static final class Gear extends Being {
        int m;
        int n = 1;
        int o = 4;
        int p = 7;
        long q;
        long r;
    }

    static final class Item extends Being {
        int m = 3;
        int n;
        long o;
        long p;
    }

    private static String read(Being b, int model, String name, int id) throws Exception {
        b.g = (short) model;
        b.h = name;
        StringBuilder sb = new StringBuilder();
        Memory.entity(b, id, sb);
        return sb.toString();
    }

    /** One piece of equipment on the ground in sight made every reading of the world fail: its expiry
     *  has the name of a being's HP. */
    private static void whatLiesOnTheGroundIsReadLikeItsBagRow() throws Exception {
        Names.forget();
        String gear = read(new Gear(), 9010, "Saviour Bracers", -10);
        check(gear.endsWith("\"facing\":9010,\"model\":9010,\"bound\":1,\"quality\":4,\"enhanced\":7}"), "equipment: " + gear);
        String item = read(new Item(), 20385, "Level 1 Ruby Shard", -9);
        check(item.endsWith("\"facing\":20385,\"model\":20385,\"count\":3,\"bound\":0}"), "an item: " + item);
        String player = read(new Living(), 5, "Hero", 1234567);
        check(player.endsWith("\"hp\":900,\"maxhp\":1000,\"class\":2,\"team\":77,\"name_color\":\"red\"}"), "a player: " + player);
        Living beast = new Living();
        beast.w = 0;
        player = read(beast, 610, "Hero", 1234567);
        check(!player.contains("class") && player.endsWith("\"team\":77}"), "fused, or a pet: no class to tell: " + player);
        check(read(new Living(), 610, "Frog belongs to Hero", 77).endsWith("\"team\":77}"), "a pet has no name colour");
        Living npc = new Living();
        npc.A = -1;
        World.inbound(appears(-40, 312, 0, "Shard Marketplace"));
        String broker = read(npc, 312, "Shard Broker", -40);
        check(broker.contains("\"kind\":\"npc\"") && broker.contains("\"server_name\":\"Shard Marketplace\"")
                && !broker.contains("team"), "an NPC the pack renames: " + broker);
        Names.forget();
    }

    static final class Me extends LivingBase {
        int C = 4;
        int L = 8;
    }

    static class LivingBase extends Being {
        int r = 900;
        int s = 1000;
        int v;
        int w;
        short A;
    }

    /** What `mem self` reads of game.i. */
    static class World85 {
        int E = 1234567;
        java.util.HashMap<Object, Object> i = new java.util.HashMap<Object, Object>();
    }

    static final class Walking extends World85 {
        int T = 5830;
    }

    private static void ourSpeedAndWalkAreRead() throws Exception {
        Memory.resetConnection();
        Me me = new Me();
        me.g = 5;
        me.h = "Hero";
        Walking world = new Walking();
        world.i.put(Integer.valueOf(1234567), me);
        StringBuilder sb = new StringBuilder();
        Memory.self(world, sb);
        check(sb.toString().contains(",\"compass\":4,\"speed\":5830,\"moves\":8") && sb.charAt(sb.length() - 1) == '}',
                "our speed and what the walk is doing: " + sb);
        World85 patched = new World85();              // a game update took the speed away
        patched.i.put(Integer.valueOf(1234567), me);
        sb = new StringBuilder();
        Memory.self(patched, sb);
        check(sb.toString().contains(",\"compass\":4,\"moves\":8") && !sb.toString().contains("speed"), "the rest still comes: " + sb);
    }

    private static int deaths(String casts, int id) {
        int n = 0;
        for (int at = casts.indexOf("[" + id + ",", casts.indexOf("\"deaths\"")); at >= 0;
                at = casts.indexOf("[" + id + ",", at + 1)) n++;
        return n;
    }

    /** game.i.b(int, short): an id and a sound alone set the being's HP to 0. */
    private static void theShortFormIsADeath() {
        long before = System.currentTimeMillis() - 1;
        World.inbound(new byte[] {42, -1, -1, -1, (byte) -71, 0, 9});
        eq(String.valueOf(deaths(World.casts(before), -71)), "1", "the short form is a death");
        World.inbound(new byte[] {42, 0, 0, 0, 71, 0, 9});
        eq(String.valueOf(deaths(World.casts(before), 71)), "0", "a player comes back: no kill");
        World.inbound(new byte[] {42, -1, -1, -1, (byte) -72, 0});
        eq(String.valueOf(deaths(World.casts(before), -72)), "0", "a message cut short says nothing");
        World.inbound(op42(-73, 500, -10, 1, 0));
        eq(String.valueOf(deaths(World.casts(before), -73)), "0", "HP left");
    }

    /** Only op=41's first section says HP (game.N.I); the fourth gives each target's sounds, the
     *  fifth its result, and both begin with the target's id. */
    private static void onlyTheFirstSectionOfACastSaysWhoDied() {
        long before = System.currentTimeMillis() - 1;
        World.inbound(op41("4152,12,Mind Whip\n4152,64200\n-81,300\n-82,0\r\n0,0,0,0\r\n\r\n-81,0\n-82,0\r\n-81,0\n-82,5,9000"));
        String got = World.casts(before);
        eq(String.valueOf(deaths(got, -81)), "0", "a target without a sound is alive: " + got);
        eq(String.valueOf(deaths(got, -82)), "1", "the one at 0 HP died");
        check(got.contains("\"targets\":[[-81,300],[-82,0]]"), "the targets as before: " + got);
        check(got.contains("\"hits\":[[-82,5,9000]]"), "and the results: " + got);
    }

    /** An area skill's results: every row of the fifth section is passed on, so each monster it
     *  killed has a hit of ours behind it (the game's own reader has no limit on these rows). */
    private static void anAreaCastKeepsEveryResultRow() {
        long before = System.currentTimeMillis() - 1;
        StringBuilder rows = new StringBuilder();
        for (int i = 0; i < 40; i++) rows.append(i > 0 ? "\n" : "").append(-500 - i).append(",1,100");
        World.inbound(op41("4152,13,Whirlwind\n4152,64200\r\n0,0,0,0\r\n\r\n\r\n" + rows));
        String got = World.casts(before);
        check(got.contains("[-500,1,100]") && got.contains("[-539,1,100]"), "all 40 result rows come through: " + got);
    }

    /** The same for the struck targets (the "id,hp" rows of the first section): another player's or
     *  our pet's area skill must show every monster it is on, not the first 16. */
    private static void anAreaCastKeepsEveryStruckTarget() {
        long before = System.currentTimeMillis() - 1;
        StringBuilder rows = new StringBuilder();
        for (int i = 0; i < 40; i++) rows.append("\n").append(-700 - i).append(",300");
        World.inbound(op41("4152,14,Whirlwind\n4152,64200" + rows));
        String got = World.casts(before);
        check(got.contains("[-700,300]") && got.contains("[-739,300]"), "all 40 struck targets come through: " + got);
    }

    /** What is sent per cast stays bounded, whatever a packet holds: 128 rows of each kind. */
    private static void aCastKeepsNoMoreRowsThanTheLimit() {
        long before = System.currentTimeMillis() - 1;
        StringBuilder targets = new StringBuilder();
        StringBuilder hits = new StringBuilder();
        for (int i = 0; i < 200; i++) {
            targets.append("\n").append(-900 - i).append(",300");
            hits.append(i > 0 ? "\n" : "").append(-900 - i).append(",1,100");
        }
        World.inbound(op41("4152,15,Whirlwind\n4152,64200" + targets + "\r\n0,0,0,0\r\n\r\n\r\n" + hits));
        String got = World.casts(before);
        check(got.contains("[-900,1,100]") && got.contains("[-1027,1,100]") && got.contains("[-1027,300]"),
                "the first 128 rows of each kind are kept: " + got);
        check(!got.contains("[-1028,1,100]") && !got.contains("[-1028,300]"), "and no more than that: " + got);
    }

    /** IN op=62: sound (2), mode, npc (4), window flags, service, then text. */
    private static byte[] menu(int mode, int npc, int flags, int service, String text) {
        byte[] t = text.getBytes(Protocol.UTF8);
        java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(10 + t.length);
        b.put((byte) 62).putShort((short) 0).put((byte) mode).putInt(npc).put((byte) flags).put((byte) service).put(t);
        return b.array();
    }

    static final class Net {
        static Net j;
        static Object other;
        Net own;
    }

    private static void theConnectionIsLookedForWhereItIsKept() {
        ClassLoader here = AgentTests.class.getClassLoader();
        String net = Net.class.getName();
        check(ChannelHunter.knownRoot(here, net, "j") != null, "the class's own instance, static");
        check(ChannelHunter.knownRoot(ChannelHunter.GAME, net, "j") != null, "by the loader the hunter asks");
        check(ChannelHunter.knownRoot(null, net, "j") == null, "Java's own loader, netty's in the game, knows none of it");
        check(ChannelHunter.knownRoot(here, net, "other") == null, "another type: not it");
        check(ChannelHunter.knownRoot(here, net, "own") == null, "not static");
        check(ChannelHunter.knownRoot(here, net, "gone") == null, "no such field: a patched client");
        check(ChannelHunter.knownRoot(here, "game.None", "j") == null, "no such class");
    }

    /** The client's own rules for a menu that arrives (game.N.U and game.i.a(game.y, short)). */
    private static void theMenusTheClientDropsAreTold() {
        int[][] none = {};
        int[][] plain = {{0, 13}};
        eq(MenuLog.fate(8, 0, 13, 40, none), MenuLog.SHOWN, "nothing open");
        eq(MenuLog.fate(8, 0, 21, 40, plain), MenuLog.SHOWN, "over a plain menu");
        eq(MenuLog.fate(8, 0, 21, 11, plain), MenuLog.CLOSES, "no text: it closes the menus");
        check(MenuLog.fate(12, 0, 21, 40, plain).startsWith("dropped"), "mode 4: only with nothing open");
        eq(MenuLog.fate(12, 0, 21, 40, none), MenuLog.SHOWN, "and nothing is");
        int[][] held = {{8, 21}};
        eq(MenuLog.fate(10, 0, 13, 40, held), MenuLog.SHOWN, "mode 2 closes what is open first, then nothing holds it");
        eq(MenuLog.fate(2, 0, 13, 40, new int[][] {{16, 13}}), MenuLog.SHOWN, "with the older text coding too");
        check(MenuLog.fate(14, 0, 13, 40, held).startsWith("dropped"), "mode 4 comes before");
        check(MenuLog.fate(8, 0, 13, 40, held).startsWith("dropped"), "flag 8 lets no other service over it");
        eq(MenuLog.fate(8, 0, 21, 40, held), MenuLog.SHOWN, "its own service it does");
        eq(MenuLog.fate(8, 16, 13, 40, held), MenuLog.SHOWN, "and a passing menu");
        int[][] passing = {{8, 21}, {16, 13}};
        check(MenuLog.fate(8, 0, 13, 40, passing).startsWith("dropped"), "flag 8 under a passing menu still holds");
        eq(MenuLog.fate(8, 0, 21, 40, passing), MenuLog.SHOWN, "but not against its own service");
        check(MenuLog.fate(8, 0, 13, 40, new int[][] {{16, 13}}).startsWith("dropped"), "a passing menu alone: the client fails");
        check(MenuLog.fate(8, 0, 13, 40, new int[][] {{4, 13}, {0, 21}}).startsWith("dropped"), "flag 4: one of a service at a time");
        eq(MenuLog.fate(8, 0, 13, 40, new int[][] {{4, 21}, {0, 13}}), MenuLog.SHOWN, "another service's flag 4 doesn't matter");
        eq(MenuLog.fate(8, 0, 13, 40, new int[][] {{0, 13}, {4, 13}}), MenuLog.SHOWN,
                "the client takes the first out and never looks at the next (seen on its own code)");
        check(MenuLog.fate(8, 32, 13, 40, new int[][] {{0, 13}, {4, 13}}).startsWith("dropped"), "with flag 32 it takes none out");

        long before = System.currentTimeMillis() - 1;
        MenuLog.note(menu(8, -40, 0, 31, "Shard Market, some rows"), held, System.currentTimeMillis());
        String got = MenuLog.since(before);
        check(got.contains("\"npc\":-40,\"service\":31,\"kind\":0,\"open\":1,\"fate\":\"dropped"), "noted: " + got);
        check(!got.contains("Market"), "no text of the menu is kept");
        World.inbound(menu(8, -41, 0, 27, "not logged in yet"));
        got = MenuLog.since(before);
        check(got.contains("\"npc\":-41,\"service\":27,\"kind\":0,\"open\":-1,\"fate\":\"unknown\""), "no world to look at: " + got);
        for (int i = 0; i < MenuLog.KEEP + 5; i++) MenuLog.note(menu(8, i, 0, 13, "a menu's text"), none, System.currentTimeMillis());
        eq(String.valueOf(MenuLog.since(0L).split("\"npc\"").length - 1), String.valueOf(MenuLog.KEEP), "only the newest are kept");
        eq(MenuLog.since(System.currentTimeMillis() + 1000L).replaceAll("\\d+", "N"), "{\"now\":N,\"menus\":[]}", "nothing newer");
        World.inbound(new byte[] {62, 0, 0, 8});
    }

    private static void protocolFindsThePositionAfterTheTimestamp() {
        long now = System.currentTimeMillis();
        byte[] m = new byte[30];
        m[0] = 36;
        for (int i = 0; i < 8; i++) m[5 + i] = (byte) (now >>> (56 - 8 * i));   // after a 4-byte counter
        eq(Protocol.positionOffset(m), 13, "the position sits just past the timestamp");
        eq(Protocol.positionOffset(new byte[30]), -1, "no timestamp, no position");
    }

    private static byte[] movement(long stamp) {
        byte[] m = new byte[30];
        m[0] = 36;
        for (int i = 0; i < 8; i++) m[5 + i] = (byte) (stamp >>> (56 - 8 * i));
        return m;
    }

    private static void positionsSurviveTheClocksFiftyDayTurn() {
        long turn = 0x19AL << 32;                       // the top four bytes of the clock change here
        eq(Protocol.positionOffset(movement(turn - 3000), turn + 2000), 13,
                "a timestamp from just before the turn, read just after it");
        eq(Protocol.positionOffset(movement(turn + 2000), turn + 2000), 13, "and one after it");
        eq(Protocol.positionOffset(movement(turn + 2000), turn + (3L << 32)), -1,
                "a stamp from another era is no timestamp");
    }

    private static void numbersStayJsonInACommaDecimalLocale() {
        java.util.Locale was = java.util.Locale.getDefault();
        java.util.Locale.setDefault(java.util.Locale.GERMANY);
        try {
            check(World.snapshot().contains("\"x\":0.00,"), "World's numbers keep their point");
            byte[] member = new byte[13];
            member[0] = 59;
            member[4] = 7;                               // id 7
            member[7] = 0x05;                            // x 1500 = 1.50 tiles
            member[8] = (byte) 0xDC;
            Team.inbound(concat(member, "Mate".getBytes(Protocol.UTF8)));
            check(Team.snapshot().contains("\"x\":1.50,"), "Team's numbers keep their point");
        } finally {
            java.util.Locale.setDefault(was);
        }
    }

    @SuppressWarnings("unchecked")
    private static void aTapLeavesAKeyAnotherConnectionHolds() throws Exception {
        java.lang.reflect.Field f = Keys.class.getDeclaredField("HELD");
        f.setAccessible(true);
        Map<String, Long> held = (Map<String, Long>) f.get(null);
        held.put("w", Long.valueOf(System.currentTimeMillis()));     // another connection walks on w
        try {
            eq(Keys.tap("w", 30), "tapped w" + Keys.ALREADY, "the tap goes as the key already is");
            check(held.containsKey("w"), "and the key stays held for the one walking on it");
        } finally {
            held.remove("w");
        }
    }

    /** Win.e as the game's hook leaves it: the player holds Shift, Left Ctrl and Alt in another window. */
    private static Keys.GuardedKeys tableWithThePlayersModifiers() {
        Map<Object, Object> table = new java.util.HashMap<Object, Object>();
        for (int vk : new int[] {160, 162, 164}) table.put(Integer.valueOf(vk), Long.valueOf(1L));
        return new Keys.GuardedKeys(table);
    }

    @SuppressWarnings("unchecked")
    private static void theGuardForgetsWhatThePlayerHoldsWhenItComesOn() throws Exception {
        java.lang.reflect.Field f = Keys.class.getDeclaredField("HELD");
        f.setAccessible(true);
        Map<String, Long> held = (Map<String, Long>) f.get(null);
        Keys.GuardedKeys g = tableWithThePlayersModifiers();
        eq(Keys.guardTable(g, true), "on", "the guard comes on");
        try {
            check(!g.containsKey(Integer.valueOf(162)) && !g.containsKey(Integer.valueOf(160))
                    && !g.containsKey(Integer.valueOf(164)), "the modifiers the player held are gone from the table");
            check(g.isEmpty(), "the real table holds nothing of theirs");
            Thread hook = new Thread(new Runnable() {
                public void run() {
                    g.remove(Integer.valueOf(162));          // the player lets go of Ctrl, on the hook's thread
                    g.remove(Integer.valueOf(160));
                    g.remove(Integer.valueOf(164));
                }
            });
            hook.start();
            hook.join();
            check(g.isEmpty(), "nothing stays held after they let go: no key becomes Ctrl+key");
        } finally {
            Keys.guardTable(g, false);
        }
        eq(Keys.guardingRuns(), 0, "and off again");

        // a modifier we hold ourselves stays held when the guard comes on again (pause, resume)
        Keys.GuardedKeys again = tableWithThePlayersModifiers();
        held.put("lctrl", Long.valueOf(System.currentTimeMillis()));
        try {
            eq(Keys.guardTable(again, true), "on", "the guard comes on with a key of ours down");
            check(again.containsKey(Integer.valueOf(162)), "the Left Ctrl we hold stays");
            check(!again.containsKey(Integer.valueOf(160)) && !again.containsKey(Integer.valueOf(164)), "the player's Shift and Alt go");
        } finally {
            held.remove("lctrl");
            Keys.guardTable(again, false);
        }
        eq(Keys.guardingRuns(), 0, "the count is back to none");
    }

    private static void theGuardGivesBackWhatThePlayerHoldsWhenItGoesOff() throws Exception {
        final Keys.GuardedKeys g = new Keys.GuardedKeys(new HashMap<Object, Object>());
        final Integer shift = Integer.valueOf(160);
        final Integer ctrl = Integer.valueOf(162);
        final Integer alt = Integer.valueOf(164);
        eq(Keys.guardTable(g, true), "on", "the guard comes on");
        eq(Keys.guardTable(g, true), "on", "two ask for it");
        Thread hook = new Thread(new Runnable() {
            public void run() {
                g.put(ctrl, Long.valueOf(1L));          // the player holds Ctrl, and let Shift go again
                g.put(shift, Long.valueOf(1L));
                g.remove(shift);
            }
        });
        hook.start();
        hook.join();
        eq(Keys.guardTable(g, false), "on", "one still asks");
        check(!g.containsKey(ctrl), "still hidden from the game's input");
        eq(Keys.guardTable(g, false), "off", "the guard goes off");
        check(g.containsKey(ctrl), "the Ctrl still held is the player's again: their shortcut has it");
        check(!g.containsKey(shift), "what they let go stays gone");
        g.remove(ctrl);
        check(g.isEmpty(), "and its release takes it out");

        eq(Keys.guardTable(g, true), "on", "on again");
        hook = new Thread(new Runnable() {
            public void run() {
                g.put(alt, Long.valueOf(1L));
                g.clear();                               // the game lets go of every key: a window, or away
            }
        });
        hook.start();
        hook.join();
        eq(Keys.guardTable(g, false), "off", "off again");
        check(g.isEmpty(), "nothing the game let go of comes back");

        eq(Keys.guardTable(g, true), "on", "on a third time");
        hook = new Thread(new Runnable() {
            public void run() {
                g.put(ctrl, Long.valueOf(1L));
            }
        });
        hook.start();
        hook.join();
        g.on = false;                                    // the guard has just gone off, giveBack not yet run
        g.remove(ctrl);                                  // and the player lets Ctrl go right then
        g.giveBack();
        check(!g.containsKey(ctrl), "one let go as the guard went off does not come back");
        eq(Keys.guardTable(g, false), "off", "off for good");
        check(g.isEmpty(), "and nothing is left held");
    }

    private static void aRefusedGuardLeavesTheCountOfRunsAlone() {
        eq(Keys.guardingRuns(), 0, "no run guards at first");
        check(Keys.guardTable(new Object(), true).startsWith("not ready"), "a table that is not a HashMap is refused");
        eq(Keys.guardingRuns(), 0, "a refusal doesn't count a run that will never turn it off");
        eq(Keys.guardTable(new Object(), false), "off", "off with nothing guarded");
        eq(Keys.guardingRuns(), 0, "and stays at none");
    }

    private static void theGameFolderIsWrittenForTheApp() throws Exception {
        java.nio.file.Path dir = java.nio.file.Files.createTempDirectory("uf-agent-test");
        try {
            BotAgent.writeGameFolder(dir);
            String got = new String(java.nio.file.Files.readAllBytes(dir.resolve("game_folder.txt")), Protocol.UTF8);
            eq(got, new File(System.getProperty("user.dir")).getAbsolutePath(), "the game's working folder, for the app");
            String pid = java.lang.management.ManagementFactory.getRuntimeMXBean().getName().split("@")[0];
            String mine = new String(java.nio.file.Files.readAllBytes(dir.resolve("agent." + pid + ".folder")), Protocol.UTF8);
            eq(mine, got, "and this game's own folder file");
        } finally {
            File[] left = dir.toFile().listFiles();
            if (left != null) for (File f : left) java.nio.file.Files.deleteIfExists(f.toPath());
            java.nio.file.Files.deleteIfExists(dir);
        }
    }

    // ---------------------------------------------------------------- own HP and MP
    private static void vitalsCreditOnlyTheAnswerToOurOwnRequest(Map<String, String> contract) {
        int us = 1234567;
        World.outbound(concat(Ask.packet(6, us), new byte[] {0, 0}));      // the map request: our id
        eq(World.selfId(), us, "our id comes from the map request");

        World.outbound(Ask.packet(22, 777));           // someone else selected
        World.inbound(answer(5000, 100, -1, -1));
        eq(Vitals.hp == 5000, false, "an answer about someone else isn't ours");

        World.outbound(Ask.packet(22, us));
        World.inbound(answer(91000, 82000, 2, 1));
        eq(Vitals.hp, 91000, "our HP from op=51");
        eq(Vitals.mp, 82000, "our MP from op=51");
        eq(Vitals.buffs, 2, "buffs from the status byte");
        eq(Vitals.debuffs, 1, "debuffs from the status byte");
        eq(Vitals.id, us, "the numbers are ours");

        World.outbound(Ask.packet(22, us));
        World.inbound(answer(90000, 80000, -1, -1));
        eq(Vitals.buffs, 0, "a short answer means no buffs");

        Vitals.hp = 91000;
        Vitals.mp = 82000;
        Vitals.buffs = 2;
        Vitals.debuffs = 1;
        Vitals.seen = 1000L;
        StringBuilder sb = new StringBuilder();
        Vitals.json(sb, 2500L);
        eq(sb.toString(), ",\"vitals\":" + contract.get("vitals"), "mem self vitals as in contract.txt");
    }

    private static void vitalsForIdZeroAreThePets() {
        World.outbound(Ask.packet(22, 0));
        World.inbound(answer(3000, 400, -1, -1));
        eq(PetInfo.vitalsHp, 3000, "id 0 is the pet: its HP");
        eq(PetInfo.vitalsMp, 400, "id 0 is the pet: its MP");
    }

    /** The points key (T): op=23 alone, or with the PK mode byte for a Priest (game.i.K). Both are
     *  our request, and the answer's amiability is kept; with no request, speech isn't taken. */
    private static void aPriestsPointsRequestIsAnsweredToo() {
        byte[] reply = concat(new byte[] {60, 0}, "0;100.0;64.5".getBytes(java.nio.charset.StandardCharsets.UTF_8));
        Points.pet = -1;
        World.inbound(reply);
        eq(Points.pet, -1.0, "no request: no amiability");
        for (byte[] ask : new byte[][] {{23}, {23, 2}}) {
            Points.pet = -1;
            World.outbound(ask);
            World.inbound(reply);
            eq(Points.pet, 64.5, "request of " + ask.length + " byte(s): the pet's amiability");
        }
    }

    /** The points key's answers as recorded from the game (56,269 replies to the one-byte request,
     *  the Priest's two-byte one too): "points;fusion[;amiability]". The amiability is always the
     *  third field - for a Priest as well, whose points are two counts ("s0 e1") - and a reply
     *  with two fields carries none: its second field is the fusion power, never the amiability. */
    private static void theAmiabilityIsTheThirdFieldForEveryClass() {
        Object[][] cases = {
            {new byte[] {23}, "0;100.0;8.5", 100.0, 8.5},           // a Hunter, pet out
            {new byte[] {23}, "300;61.0;69.9", 61.0, 69.9},         // a Warrior's full rage
            {new byte[] {23}, "0;100.0", 100.0, -1.0},              // no pet out
            {new byte[] {23, 1}, "s0 e1; 79.3; 64.5", 79.3, 64.5},  // a Priest with a pet
            {new byte[] {23, 1}, "s0 e0; 81.3", 81.3, -1.0},        // a Priest without one
        };
        for (Object[] c : cases) {
            byte[] text = ((String) c[1]).getBytes(java.nio.charset.StandardCharsets.UTF_8);
            Points.pet = -1;
            Points.fusion = -1;
            World.outbound((byte[]) c[0]);
            World.inbound(concat(new byte[] {60, 9}, text));
            eq(Points.fusion, (Double) c[2], c[1] + ": the fusion power is the second field");
            eq(Points.pet, (Double) c[3], c[1] + ": the amiability is the third field");
        }
    }

    private static void askPacketIsTheOwnHpKeysRequest(Map<String, String> contract) {
        StringBuilder sb = new StringBuilder();
        for (byte b : Ask.packet(Ask.OP_VITALS, 1234567)) sb.append(sb.length() == 0 ? "" : " ").append(b & 0xFF);
        eq(sb.toString(), contract.get("ask_packet"), "ask vitals sends what R sends");
    }

    /** `ask sheet`: the sheet key's bytes go out; the sheet that answers is read and held back from
     *  the game (World.inbound true), one sheet per request, never someone else's, never late. */
    private static void aSheetWeAskedForIsReadAndKeptFromTheGame(Map<String, String> contract) {
        eq(bytes(Ask.sheetPacket(1234567)), contract.get("sheet_packet"), "ask sheet sends what the sheet key sends");
        int us = 1234567;
        World.outbound(concat(Ask.packet(6, us), new byte[] {0, 0}));      // our id, from the map request
        long now = System.currentTimeMillis();

        eq(World.inbound(sheet(us, 1000)), false, "a sheet nobody asked for reaches the game as before");
        eq(Sheet.contribution, 1000L, "and is still read");

        Sheet.expectQuiet(now);
        eq(World.inbound(sheet(777, 5)), false, "someone else's sheet is the player's to see");
        eq(World.inbound(sheet(us, 1200)), true, "the sheet that answers ask sheet is kept from the game");
        eq(Sheet.contribution, 1200L, "and read all the same");
        eq(Sheet.dropSeconds, 3 * 3600 + 25 * 60, "the drop time with it");
        check(Sheet.vitality == 44.7, "and the Vitality left: " + Sheet.vitality);
        eq(World.inbound(sheet(us, 1300)), false, "one request, one sheet: the next is the player's");

        Sheet.expectQuiet(now - Sheet.QUIET_WAIT_MS - 1000);
        eq(World.inbound(sheet(us, 1400)), false, "an answer far too late is the player's own sheet");
        Sheet.expectQuiet(now);
        Sheet.expectQuiet(0);
        eq(World.inbound(sheet(us, 1500)), false, "a request that never went out holds nothing back");
    }

    /** The card's sheet entry, running and paused, as the recorder caught them (2026-11-11), and
     *  `xpbonus` sending its one toggle byte only when the sheet says the card is the other way. */
    private static void theExperienceCardIsReadAndToggledOnlyFromAFreshSheet() {
        int us = 1234567;
        World.outbound(concat(Ask.packet(6, us), new byte[] {0, 0}));
        String head = "(1(Someone)1)|||((," + us + ";))|||Hunter|||;|||male |||. level 79|||HP 1/2|||MP 3/4|||";
        String running = head + "14\r22\r\r\r\r\r\rPause EXP bonus will be deducted by one minute, and pause is"
                + " invalid in dungeon. Are you sure you want to pause?\r\r\r\r30% EXP bonus; press to pause\r"
                + "28 minutes 55 seconds remaining\r8\r14,16|||Morality 2000;white name";
        World.inbound(concat(new byte[] {62}, running.getBytes(Protocol.UTF8)));
        eq(Sheet.expBonus, 30, "the running card's bonus");
        eq(Sheet.expPaused, false, "running");
        eq(Sheet.expSeconds, 28 * 60 + 55, "its time left");
        eq(Sheet.morality, 2000L, "Morality");
        String paused = head + "12\r22\r\r\r\r\r\r\r\r\r\r30% EXP bonus\rPaused; press to resume\r1 hour 2 minutes"
                + " remaining|||Morality -1200;black name";
        World.inbound(concat(new byte[] {62}, paused.getBytes(Protocol.UTF8)));
        eq(Sheet.expPaused, true, "paused");
        eq(Sheet.expSeconds, 3720, "an hour and two minutes");
        eq(Sheet.morality, -1200L, "a black name");
        // inside a dungeon: no pause, only the bonus and the time ("minutes56", as the game writes it)
        String dungeon = head + "8\r22\r30% EXP bonus;29 minutes56 seconds remaining|||Morality 2000;white name";
        World.inbound(concat(new byte[] {62}, dungeon.getBytes(Protocol.UTF8)));
        eq(Sheet.expBonus, 30, "a dungeon's card entry is a card too");
        eq(Sheet.expPaused, false, "running (it can't be paused there)");
        eq(Sheet.expSeconds, 29 * 60 + 56, "its time, read with no space after minutes");
        String rows = head + "8\r22\r30% EXP bonus\r1 hour2 minutes remaining|||Morality 2000;white name";
        World.inbound(concat(new byte[] {62}, rows.getBytes(Protocol.UTF8)));
        eq(Sheet.expSeconds, 3720, "an hour and two minutes, as separate rows");
        World.inbound(concat(new byte[] {62}, head.getBytes(Protocol.UTF8)));
        eq(Sheet.expBonus, 0, "no entry: no card");
        eq(Sheet.expSeconds, -1, "and no time left");

        eq(bytes(Ask.expTogglePacket()), "37 22", "pause and resume send 25 16");
        long now = 1_000_000L;
        eq(Ask.xpBonusRefusal("pause", true, now, now - 1000, 0, 30, false), null, "pause a running card");
        eq(Ask.xpBonusRefusal("resume", true, now, now - 1000, 0, 30, true), null, "resume a paused one");
        check(Ask.xpBonusRefusal("pause", true, now, now - 1000, 0, 30, true) != null, "not pause it twice");
        check(Ask.xpBonusRefusal("resume", true, now, now - 1000, 0, 30, false) != null, "not resume a running one");
        check(Ask.xpBonusRefusal("pause", true, now, now - 1000, 0, 0, false) != null, "no card, nothing sent");
        check(Ask.xpBonusRefusal("pause", true, now, now - Ask.EXP_SHEET_MS - 1, 0, 30, false) != null, "an old sheet");
        check(Ask.xpBonusRefusal("pause", true, now, now - 1000, now - 500, 30, false) != null,
              "no second toggle before a sheet that came after the first");
        check(Ask.xpBonusRefusal("pause", false, now, now - 1000, 0, 30, false) != null, "someone else's sheet");
        check(Ask.xpBonusRefusal("flip", true, now, now - 1000, 0, 30, false).startsWith("error"), "pause or resume only");
    }

    /** An IN op=62 character sheet as the server sends it (the parts Sheet reads). */
    private static byte[] sheet(int id, long contribution) {
        String text = "(1(Someone)1)|||((," + id + ";))|||Hunter|||;|||male |||. level 79|||; Contribution "
                + contribution + "|||HP 40000/50000|||MP 30000/45000|||marked targets 0|||fusion power 99.8|||"
                + "load 2000/4000|||Vitality 44.7; Press to buy|||public area drop 3 hours 25 minutes  remaining";
        return concat(new byte[] {62}, text.getBytes(Protocol.UTF8));
    }

    private static void usePacketIsTheUseKeysRequest(Map<String, String> contract) {
        eq(bytes(Act.packet(1234567)), contract.get("use_packet"), "use sends what the use key sends");
        eq(bytes(Act.discardPacket(1234567, 1)), "18 0 0 18 214 135 255 255 255 255",
                "discarding one sends what the game's discard sends");
        eq(bytes(Act.discardPacket(1234567, 3)), "18 0 0 18 214 135 255 255 255 253",
                "three of a stack go in one packet with minus three");
    }

    private static String bytes(byte[] packet) {
        StringBuilder sb = new StringBuilder();
        for (byte b : packet) sb.append(sb.length() == 0 ? "" : " ").append(b & 0xFF);
        return sb.toString();
    }

    /** Live (2026-11-24): a piece thrown away from the bag's equipment tab went as 12 01 00fef144 02. */
    private static void equipmentIsThrownAsTheGameThrowsIt() {
        byte[] p = Act.gearDiscardPacket(16707908);
        StringBuilder hex = new StringBuilder();
        for (byte b : p) hex.append(String.format("%02x", b & 0xFF));
        eq(hex.toString(), "120100fef14402", "the equipment discard packet");
        hex.setLength(0);
        for (byte b : Act.gearInfoPacket(16707907)) hex.append(String.format("%02x", b & 0xFF));
        eq(hex.toString(), "140100fef143", "the equipment details packet (G)");
        // live (2026-11-26): Four Star Attack Medal (13428675) taken off as 12 01 00cce7c3 01, worn again as ... 00
        hex.setLength(0);
        for (byte b : Act.gearWearPacket(13428675, false)) hex.append(String.format("%02x", b & 0xFF));
        eq(hex.toString(), "120100cce7c301", "the take-off packet");
        hex.setLength(0);
        for (byte b : Act.gearWearPacket(13428675, true)) hex.append(String.format("%02x", b & 0xFF));
        eq(hex.toString(), "120100cce7c300", "the wear packet");
    }

    // ---------------------------------------------------------------- chat queue
    private static void chatQueueCutsLongTextAtSpaces() {
        eq(ChatQueue.split("hello").size(), 1, "a short line is one part");
        eq(ChatQueue.split("   ").size(), 0, "nothing to send is no part");

        StringBuilder words = new StringBuilder();
        while (words.length() < 450) words.append("farming ");
        String text = words.toString().trim();
        List<String> parts = ChatQueue.split(text);
        eq(parts.size(), 3, "450 characters go in three parts");
        StringBuilder back = new StringBuilder();
        for (String p : parts) {
            check(p.length() <= ChatQueue.MOST, "a part fits the chat box: " + p.length());
            check(!p.startsWith(" ") && !p.endsWith(" "), "a part is cut at a space");
            back.append(back.length() == 0 ? "" : " ").append(p);
        }
        eq(back.toString(), text, "the parts put together are the text");

        StringBuilder word = new StringBuilder();
        for (int i = 0; i < 250; i++) word.append('x');
        parts = ChatQueue.split(word.toString());
        eq(parts.size(), 2, "a word longer than the box is cut hard");
        eq(parts.get(0).length(), ChatQueue.MOST, "the hard cut is at the limit");

        StringBuilder exact = new StringBuilder();
        for (int i = 0; i < ChatQueue.MOST; i++) exact.append('y');
        eq(ChatQueue.split(exact.toString()).size(), 1, "exactly the limit is one part");
    }

    // ---------------------------------------------------------------- commands
    private static void commandsAnswerWithoutTheGame() {
        boolean[] armed = {false};
        boolean[] guarded = {false};
        java.util.Set<String> mine = new java.util.HashSet<String>();
        eq(StateServer.handle("version", armed, mine, guarded), "mwagent " + StateServer.VERSION, "version");
        check(StateServer.handle("loginaccount", armed, mine, guarded).startsWith("{\"ok\":"), "saved account query");
        eq(StateServer.handle("gameready", armed, mine, guarded),
                "{\"ok\":true,\"ready\":false,\"why\":\"no game window\"}", "no window yet: not ready, no arm needed");
        eq(StateServer.handle("autologin account@example.com 123", armed, mine, guarded),
                "refused: send 'arm' first", "automatic login needs arm");
        check(StateServer.handle("autologinstatus", armed, mine, guarded).startsWith("{\"ok\":"),
                "automatic login status");
        for (String sound : new String[] {"soundstatus", "sounds 0", "soundwatch off", "soundmute off", "soundlisten off"}) {
            check(!StateServer.handle(sound, armed, mine, guarded).startsWith("unknown command"),
                    "the Sound Silencer command stays: " + sound);
        }
        eq(StateServer.handle("ping", armed, mine, guarded), "pong", "ping");
        eq(StateServer.handle("voicefix off", armed, mine, guarded), "unknown", "no voice player loaded: nothing to switch");
        eq(StateServer.handle("injected", armed, mine, guarded), "unknown", "no game class loaded: no switch for the keys other programs send");
        eq(StateServer.handle("injected off", armed, mine, guarded), "unknown", "... and nothing to switch");
        eq(StateServer.handle("frobnicate", armed, mine, guarded), "unknown command: frobnicate", "unknown");
        eq(StateServer.handle("ask vitals", armed, mine, guarded), "refused: send 'arm' first", "ask needs arm");
        eq(StateServer.handle("key j", armed, mine, guarded), "refused: send 'arm' first", "keys need arm");
        eq(StateServer.handle("say 1 hi", armed, mine, guarded), "refused: send 'arm' first", "say needs arm");
        eq(StateServer.handle("use 5", armed, mine, guarded), "refused: send 'arm' first", "use needs arm");
        eq(StateServer.handle("select 5", armed, mine, guarded), "refused: send 'arm' first", "select needs arm");
        eq(StateServer.handle("slot 1", armed, mine, guarded), "refused: send 'arm' first", "slot needs arm");
        eq(StateServer.handle("typepaste a\\nb", armed, mine, guarded), "refused: send 'arm' first", "typepaste needs arm");
        eq(StateServer.handle("cast 21 -7", armed, mine, guarded), "refused: send 'arm' first", "cast needs arm");
        eq(StateServer.handle("shardsell 20385 1", armed, mine, guarded), "refused: send 'arm' first",
                "shardsell needs arm");
        eq(StateServer.handle("sharddirect 20385 1", armed, mine, guarded), "refused: send 'arm' first",
                "sharddirect needs arm");
        eq(StateServer.handle("sharddirectall 20385 1", armed, mine, guarded), "refused: send 'arm' first",
                "sharddirectall needs arm");
        eq(StateServer.handle("discarddirectall 5", armed, mine, guarded), "refused: send 'arm' first",
                "discarddirectall needs arm");
        eq(StateServer.handle("arm", armed, mine, guarded), "armed", "arm");
        eq(TextInput.unescape("a\\nb"), "a\nb", "a backslash and n is a line feed");
        eq(TextInput.unescape("a\\\\nb"), "a\\nb", "two backslashes are one, and the n after them is plain");
        eq(TextInput.unescape("c:\\x \\"), "c:\\x \\", "any other backslash stays, even the last one");
        eq(TextInput.unescape("one line"), "one line", "text without a backslash is unchanged");
        eq(StateServer.handle("typepaste", armed, mine, guarded), "missing argument in: typepaste", "typepaste needs its text");
        check(StateServer.handle("typepaste a\\nb", armed, mine, guarded).startsWith("refused: "),
                "typepaste with no game window is refused");
        check(StateServer.handle("autologin account@example.com bad", armed, mine, guarded).contains("invalid character id"),
                "automatic login validates the character id");
        check(StateServer.handle("autologin account@example.com 123 S3", armed, mine, guarded).contains("invalid saved server"),
                "automatic login validates the saved server");
        eq(StateServer.handle("slot 1", armed, mine, guarded), "error: the attack page can't be read",
                "slot without a game says so instead of throwing");
        check(StateServer.handle("slot 11", armed, mine, guarded).startsWith("error: nowin"),
                "a second-page slot needs no attack page, only the game");
        eq(StateServer.handle("slot 21", armed, mine, guarded), "error: slot 1-20", "past the second page");
        eq(StateServer.handle("slot 0", armed, mine, guarded), "error: slot 1-20", "no slot 0 either");
        eq(Act.slotFor(3, 0), 3, "key 3 on page 1 is slot 3");
        eq(Act.slotFor(3, 1), 13, "... and slot 13 with page 2 up, as the game's own key does");
        eq(Act.slotFor(13, 0), 13, "slot 13 is the second page's key 3 whatever page is up");
        eq(Act.slotFor(20, -1), 20, "... even one that can't be read");
        eq(Act.slotFor(10, -1), -1, "a key number needs the page");
        eq(StateServer.handle("slot 2 sideways", armed, mine, guarded), "error: slot <1-20> [sustain] [lock]",
                "slot with a word it doesn't know");
        eq(StateServer.handle("slot x", armed, mine, guarded), "bad number in: slot x", "slot a bad number");
        check(StateServer.handle("use 5", armed, mine, guarded).startsWith("error: nowin"),
                "use without a game says so instead of throwing");
        check(StateServer.handle("select 5", armed, mine, guarded).startsWith("error: nowin"),
                "select without a game says so instead of throwing");
        eq(StateServer.handle("use", armed, mine, guarded), "error: use <id>", "use what");
        eq(StateServer.handle("select x", armed, mine, guarded), "bad number in: select x", "select a bad id");
        check(StateServer.handle("cast 21 -7", armed, mine, guarded).startsWith("error: nowin"),
                "cast without a game says so instead of throwing");
        eq(StateServer.handle("cast 21", armed, mine, guarded), "error: cast <skill> <target>", "cast at what");
        eq(StateServer.handle("cast x -7", armed, mine, guarded), "bad number in: cast x -7", "cast a bad skill");
        eq(StateServer.handle("ask", armed, mine, guarded), "error: ask vitals|petvitals|sheet", "ask what");
        eq(StateServer.handle("ask vitals", armed, mine, guarded), "error: the game's connection wasn't found",
                "ask without a game says so instead of throwing");
        eq(StateServer.handle("say 1", armed, mine, guarded), "error: say <0-6> <text>", "say without text");
        eq(StateServer.handle("pms x", armed, mine, guarded), "bad number in: pms x", "a bad number is answered");
        check(StateServer.handle("menu", armed, mine, guarded).startsWith("{\"ok\":false"),
                "menu without a game answers with an error, not a throw");
        check(StateServer.handle("pick shard_market 20385", armed, mine, guarded).startsWith("error: "),
                "pick without a game says so and chooses nothing");
        eq(StateServer.handle("pick shard_market x", armed, mine, guarded), "bad number in: pick shard_market x",
                "pick a bad id");
        eq(StateServer.handle("pick shard_market", armed, mine, guarded), "error: pick <layout> <id> [buy|sell]",
                "pick what");
        // choose: the bot treats `refused:` and an `error:` for a read that failed before the agent touched
        // anything (busy, noworld, nowin, fields moved) as "nothing chosen", any other error as "may have been"
        boolean[] cold = {false};
        eq(StateServer.handle("choose 0 0 1", cold, mine, guarded), "refused: send 'arm' first",
                "choose is armed like the other actions");
        boolean[] ready = {true};
        eq(StateServer.handle("choose 0 0", ready, mine, guarded), "error: choose <row> <col> <sig> [instance]",
                "choose needs the row, column and signature");
        eq(StateServer.handle("choose 0 0 1 2 3", ready, mine, guarded), "error: choose <row> <col> <sig> [instance]",
                "choose takes at most the instance after the signature");
        eq(StateServer.handle("choose 0 x 1", ready, mine, guarded), "bad number in: choose 0 x 1", "choose a bad column");
        eq(StateServer.handle("choose 0 0 1 x", ready, mine, guarded), "bad number in: choose 0 0 1 x",
                "choose a bad instance");
        String noGame = StateServer.handle("choose 0 0 1 7", ready, mine, guarded);
        check(noGame.startsWith("error: noworld:") || noGame.startsWith("error: nowin:") || noGame.startsWith("refused:"),
                "choose without a game says nothing was chosen, in the words the bot knows: " + noGame);
        eq(StateServer.handle("shardsell 20385", armed, mine, guarded), "error: shardsell <item id> <count>",
                "shardsell needs both numbers");
        eq(StateServer.handle("shardsell x 1", armed, mine, guarded), "bad number in: shardsell x 1",
                "shardsell checks the item id");
        eq(StateServer.handle("sharddirect 20385", armed, mine, guarded), "error: sharddirect <item id> <count>",
                "sharddirect needs both numbers");
        eq(StateServer.handle("sharddirectall 20385", armed, mine, guarded),
                "error: sharddirectall <item id> <count> ...", "sharddirectall needs pairs");
        eq(StateServer.handle("sharddirectall x 1", armed, mine, guarded), "bad number in: sharddirectall x 1",
                "sharddirectall checks item ids");
        eq(StateServer.handle("discarddirectall", armed, mine, guarded), "error: discarddirectall <uid> ...",
                "discarddirectall needs ids");
        eq(StateServer.handle("discarddirectall x", armed, mine, guarded), "bad number in: discarddirectall x",
                "discarddirectall checks item ids");
        boolean[] unarmed = {false};
        eq(StateServer.handle("pick shard_trade 20385 sell", unarmed, mine, guarded), "refused: send 'arm' first",
                "pick needs arm");
    }

    /** The state server takes keys and chat from whoever connects, so it must never be reachable
     *  from another machine: it binds 127.0.0.1 and nothing wider (not 0.0.0.0, not a LAN address). */
    private static void theStateServerListensOnLoopbackOnly() throws Exception {
        java.net.ServerSocket server = StateServer.bind();
        check(server != null, "the state server found a free port in its range");
        if (server == null) return;
        try {
            eq(server.getInetAddress().getHostAddress(), "127.0.0.1", "the state server binds 127.0.0.1");
            check(server.getInetAddress().isLoopbackAddress(), "a loopback address, nothing off this machine");
            check(server.getLocalPort() >= StateServer.FIRST_PORT && server.getLocalPort() <= StateServer.LAST_PORT,
                    "a port in the agent's own range");
        } finally {
            server.close();
        }
    }

    private static void directShardPacketUsesTheVerifiedLayout() {
        eq(bytes(Dialogs.shardPacket(-44, 20485, 24, 1)),
                "34 255 255 255 212 31 0 0 0 3 0 0 80 5 0 0 0 24 0 0 0 1",
                "direct shard sell is the verified broker command");
    }

    // ---------------------------------------------------------------- shop and Shard Market menus
    // The menus as dialogs.log recorded them (flags, options, cmd): the Shard Broker's list, what a
    // shard opens, and a potion seller's list.
    private static final String[][] MARKET_ROWS = {
        {"Weapon Enhance Crystal Shard", "4000"}, {"Equipment Enhance Crystal Shard", "1000"},
        {"Level 1 Ruby Shard", "2550"}, {"Level 1 Sapphire Shard", "20"}, {"Level 1 Tiger Eye Stone Shard", "2320"},
        {"Level 1 Opal Shard", "2540"}, {"Level 1 Spinel Shard", "20"}, {"Level 1 Aquamarine Shard", "22"},
        {"Level 1 Garnet Shard", "4020"}, {"Level 1 Blond Jade Shard", "5850"}, {"Level 1 Grape Stone Shard", "56"},
        {"Level 1 Olivine Shard", "22"}, {"Level 1 Topaz Shard", "535"}, {"Level 1 Obsidian Shard", "2635"},
        {"Level 1 Sunlight Stone Shard", "26"}, {"Level 1 Moonstone Shard", "2455"}, {"Level 1 Turquoise Shard", "1405"},
    };
    private static final String[] SHOP_ROWS = {"Small Red Potion", "Small Blue Potion", "Medium Red Potion",
        "Medium Blue Potion", "Large Red Potion", "Large Blue Potion", "Pet Small Red Potion", "Pet Small Blue Potion",
        "Pet Medium Red Potion", "Pet Medium Blue Potion", "Pet Large Red Potion", "Pet Large Blue Potion"};

    private static Menus.Entry z(int flags, int[] cmd, String... options) {
        return new Menus.Entry(flags, options, cmd);
    }

    private static java.util.List<Menus.Entry> row(Menus.Entry... cells) {
        return new java.util.ArrayList<Menus.Entry>(java.util.Arrays.asList(cells));
    }

    private static Menus.Menu market() {
        Menus.Menu m = new Menus.Menu();
        m.rows.add(row(z(0, null, "Welcome to Shard  Market"), z(8, new int[] {4}, "View description")));
        for (int i = 0; i < MARKET_ROWS.length; i++) {
            int price = Integer.parseInt(MARKET_ROWS[i][1]);
            m.rows.add(row(z(8, new int[] {1, Menus.SHARD_MARKET_IDS[i], price}, MARKET_ROWS[i][0],
                    "Unit price " + price + " arnebia")));
        }
        return m;
    }

    private static Menus.Menu trade(int id, int price) {
        Menus.Menu m = new Menus.Menu();
        m.rows.add(row(z(13, new int[] {2, id, price, 0}, "buy")));
        m.rows.add(row(z(13, new int[] {3, id, price, 0}, "sell")));
        return m;
    }

    private static Menus.Menu shop() {
        Menus.Menu m = new Menus.Menu();
        int[] prices = {60, 60, 150, 150, 450, 450, 120, 120, 300, 300, 1000, 1000};
        for (int i = 0; i < SHOP_ROWS.length; i++) {
            m.rows.add(row(z(9, new int[] {1, Menus.POTION_SHOP_IDS[i], 0}, SHOP_ROWS[i],
                    "unit price " + prices[i] + " arnebia", "Recover some HP")));
        }
        return m;
    }

    private static String placed(Menus.Menu m, String layout, int id, String action) {
        try {
            int[] at = Menus.place(m, layout, id, action);
            return "placed " + at[0] + "," + at[1];
        } catch (Menus.Refused r) {
            return "refused: " + r.getMessage();
        }
    }

    private static void theLoggedShopAndMarketMenusAreRecognised() {
        eq(Menus.classify(market()), Menus.SHARD_MARKET, "the Shard Broker's list");
        check(Menus.verified(market(), Menus.SHARD_MARKET), "in the verified order");
        eq(Menus.classify(trade(20425, 2175)), Menus.SHARD_TRADE, "what a shard opens");
        eq(Menus.classify(shop()), Menus.POTION_SHOP, "a potion seller's list");
        check(Menus.verified(shop(), Menus.POTION_SHOP), "in the verified order");
        Menus.Menu storehouse = new Menus.Menu();
        storehouse.rows.add(row(z(0, null, "item storage")));
        storehouse.rows.add(row(z(0, null, "deposit item")));
        eq(Menus.classify(storehouse), Menus.UNKNOWN, "a menu without commands is none of them");
        Menus.Menu marketplace = new Menus.Menu();      // the players' marketplace, also "buy"
        marketplace.rows.add(row(z(12, new int[] {2, -1, 0, 1}, "buy goods")));
        marketplace.rows.add(row(z(8, new int[] {4}, "sell goods")));
        eq(Menus.classify(marketplace), Menus.UNKNOWN, "the players' marketplace is not the shard trade");
        eq(Menus.classify(new Menus.Menu()), Menus.UNKNOWN, "an empty menu");
        eq(Menus.classify(null), Menus.UNKNOWN, "no menu");
    }

    private static void aVerifiedIndexIsChosenOnlyForItsItem() {
        eq(placed(market(), Menus.SHARD_MARKET, 20385, null), "placed 3,0", "Level 1 Ruby Shard is row 3");
        eq(placed(market(), Menus.SHARD_MARKET, 20665, null), "placed 17,0", "the last shard, row 17");
        eq(placed(shop(), Menus.POTION_SHOP, 23387, null), "placed 4,0", "Large Red Potion is row 4");
        eq(placed(trade(20425, 2175), Menus.SHARD_TRADE, 20425, "sell"), "placed 1,0", "sell is row 1");
        eq(placed(trade(20425, 2175), Menus.SHARD_TRADE, 20425, "buy"), "placed 0,0", "buy is row 0");
    }

    private static Menus.Menu npcMenu(String... texts) {
        Menus.Menu m = new Menus.Menu();
        for (int i = 0; i < texts.length; i++) {
            m.rows.add(row(new Menus.Entry(8, texts[i], new String[] {texts[i]}, new int[] {7, i})));
        }
        return m;
    }

    private static String chosenAt(Menus.Menu m, int row, int col, int sig) {
        try {
            Menus.Entry e = Menus.chosen(m, row, col, sig);
            return "chosen " + e.name();
        } catch (Menus.Refused r) {
            return "refused: " + r.getMessage();
        }
    }

    private static String detailAt(Menus.Menu m, int row, int col, int sig) {
        try {
            Menus.Entry e = Menus.detailed(m, row, col, sig);
            return "detailed " + e.cmd[1];
        } catch (Menus.Refused r) {
            return "refused: " + r.getMessage();
        }
    }

    private static void detailsAreAskedOnlyForAMarketLotInTheMenuItWasReadFrom() {
        Menus.Menu m = new Menus.Menu();
        m.rows.add(row(new Menus.Entry(8, "Materials; Press to select category", new String[] {"Materials"}, new int[] {1})));
        m.rows.add(row(new Menus.Entry(73, "4 Insulating glue;Unit price 15000 gold coins", new String[0], new int[] {3, 261429, 0})));
        m.rows.add(row(new Menus.Entry(74, "Mutant Slayer;common ;Price: 2000 gold coins", new String[0], new int[] {3, 260864})));
        m.rows.add(row(new Menus.Entry(12 | 0x40 | 0x2000, "another request", new String[0], new int[] {5})));
        int sig = Menus.signature(m);
        eq(detailAt(m, 1, 0, sig), "detailed 261429", "an item lot (flags 73)");
        eq(detailAt(m, 2, 0, sig), "detailed 260864", "an equipment lot (flags 74)");
        eq(detailAt(m, 0, 0, sig), "refused: that entry has no details (flags 8)", "the category entry has none");
        eq(detailAt(m, 3, 0, sig), "refused: that entry has no details (flags " + (12 | 0x40 | 0x2000) + ")",
                "0x2000 sends another request, never the details one");
        eq(detailAt(m, 1, 0, sig + 1), "refused: the menu changed since it was read", "another page: nothing asked");
        eq(detailAt(m, 4, 0, sig), "refused: no entry at row 4 col 0", "past the last row");
    }

    private static void aMenuEntryIsChosenOnlyInTheMenuItWasReadFrom() {
        Menus.Menu m = npcMenu("Fly to Tulip", "Fly to Holy Blood", "Leave");
        int sig = Menus.signature(m);
        eq(Menus.signature(npcMenu("Fly to Tulip", "Fly to Holy Blood", "Leave")), sig,
                "the same content reads the same signature every time");
        eq(chosenAt(m, 1, 0, sig), "chosen Fly to Holy Blood", "the entry at the row and column read");
        eq(chosenAt(m, 2, 0, sig), "chosen Leave", "the last row");
        check(Menus.signature(npcMenu("Fly to Holy Blood", "Fly to Tulip", "Leave")) != sig, "two rows swapped");
        check(Menus.signature(npcMenu("Fly to Tulip", "Fly to Holy Blood")) != sig, "a row gone");
        check(Menus.signature(npcMenu("Fly to Tulip", "Fly to Holy Blood", "Leave", "More")) != sig, "a row more");
        Menus.Menu other = npcMenu("Fly to Tulip", "Fly to Holy Blood", "Leave");
        other.rows.get(1).set(0, new Menus.Entry(8, "Fly to Holy Blood", new String[] {"Fly to Holy Blood"}, new int[] {7, 9}));
        check(Menus.signature(other) != sig, "the same text sending another command");
        eq(chosenAt(npcMenu("Fly to Holy Blood", "Fly to Tulip", "Leave"), 1, 0, sig),
                "refused: the menu changed since it was read", "another menu: nothing chosen");
        eq(chosenAt(m, 3, 0, sig), "refused: no entry at row 3 col 0", "past the last row");
        eq(chosenAt(m, 0, 1, sig), "refused: no entry at row 0 col 1", "past the row's last column");
        eq(chosenAt(m, -1, 0, sig), "refused: no entry at row -1 col 0", "before the first row");
        Menus.Menu gap = npcMenu("Ali");
        gap.rows.get(0).add(null);
        eq(chosenAt(gap, 0, 1, Menus.signature(gap)), "refused: no entry at row 0 col 1", "an empty cell");
        eq(chosenAt(new Menus.Menu(), 0, 0, Menus.signature(new Menus.Menu())), "refused: the menu has no rows",
                "an empty menu");
        eq(chosenAt(market(), 17, 0, Menus.signature(market())), "chosen Level 1 Turquoise Shard",
                "a verified layout's row too");
    }

    private static void aChangedOrUnexpectedMenuIsRefused() {
        Menus.Menu swapped = market();
        java.util.Collections.swap(swapped.rows, 3, 4);
        check(!Menus.verified(swapped, Menus.SHARD_MARKET), "two rows swapped: not the verified order");
        check(placed(swapped, Menus.SHARD_MARKET, 20385, null).startsWith("refused: shard_market changed"),
                "and nothing is chosen in it");
        Menus.Menu shorter = market();
        shorter.rows.remove(shorter.rows.size() - 1);
        check(placed(shorter, Menus.SHARD_MARKET, 20385, null).startsWith("refused: shard_market changed"),
                "a row gone: changed");
        Menus.Menu longer = shop();
        longer.rows.add(row(z(9, new int[] {1, 99999, 0}, "Huge Red Potion", "unit price 2000 arnebia")));
        check(placed(longer, Menus.POTION_SHOP, 23387, null).startsWith("refused: potion_shop changed"),
                "a new item in the shop: changed");
        check(placed(market(), Menus.SHARD_MARKET, 12345, null).startsWith("refused: item 12345 is not"),
                "an item the verified layout doesn't have");
        check(placed(shop(), Menus.SHARD_MARKET, 23387, null).startsWith("refused: the open menu is potion_shop"),
                "the shop is not the Shard Market");
        check(placed(market(), Menus.SHARD_TRADE, 20385, "sell").startsWith("refused: the open menu is shard_market"),
                "selling needs the buy/sell menu open");
        check(placed(trade(20425, 2175), Menus.SHARD_TRADE, 20385, "sell").startsWith("refused: row 1 holds item 20425"),
                "the buy/sell menu of another shard: refused, so the wrong shard is never sold");
        check(placed(trade(20425, 2175), Menus.SHARD_TRADE, 20425, null).startsWith("refused: shard_trade needs"),
                "buy or sell must be said");
        check(placed(trade(20425, 2175), Menus.SHARD_TRADE, 20425, "steal").startsWith("refused: shard_trade needs"),
                "and nothing else");
        check(placed(market(), Menus.SHARD_MARKET, 20385, "sell").startsWith("refused: shard_market takes no action"),
                "the list itself takes no buy or sell");
        Menus.Menu flipped = new Menus.Menu();          // sell on top: not the layout, so nothing chosen
        flipped.rows.add(row(z(13, new int[] {3, 20425, 2175, 0}, "sell")));
        flipped.rows.add(row(z(13, new int[] {2, 20425, 2175, 0}, "buy")));
        eq(Menus.classify(flipped), Menus.UNKNOWN, "buy and sell the other way round is not the verified layout");
        check(placed(flipped, Menus.SHARD_TRADE, 20425, "buy").startsWith("refused: the open menu is unknown"),
                "so a buy is never sent as a sell");
    }

    private static void theMenuReplyIsTheContracts(Map<String, String> contract) {
        eq(Menus.describe(trade(20425, 2175)), contract.get("menu_trade"), "the buy/sell menu's reply");
        String m = Menus.describe(market());
        check(m.startsWith("{\"ok\":true,\"layout\":\"shard_market\",\"verified\":true,\"items\":[{\"row\":1,"),
                "the market's reply: " + m.substring(0, Math.min(120, m.length())));
        check(m.contains("{\"row\":3,\"col\":0,\"id\":20385,\"name\":\"Level 1 Ruby Shard\",\"price\":2550}"),
                "each shard with its row, id and price");
        check(Menus.describe(shop()).contains("\"id\":23387,\"name\":\"Large Red Potion\",\"price\":450}"),
                "a shop row's price is the one it shows");
        eq(Menus.describe(new Menus.Menu()), "{\"ok\":true,\"layout\":\"unknown\",\"verified\":false,\"items\":[]}",
                "an unknown menu lists nothing");
    }

    // ---------------------------------------------------------------- voice
    private static final String VOICE_NAME = "0123456789abcdef0123456789ABCDEF";

    private static void voiceFramesAndNames() throws Exception {
        byte[] file = {1, 2, 9, 9, 7, 1, 5};                   // two frames of 2 bytes, then part of one
        List<byte[]> f = Voice.frames(file);
        eq(f.size(), 2, "voice frames: 01 <frame length>, then the frames; a part frame left out");
        eq(f.get(1)[0], (byte) 7, "the second frame's byte");
        eq(Voice.frames(new byte[] {2, 2, 9, 9}).size(), 0, "not a voice file");
        eq(Voice.millis(file), 40L, "20 ms a frame");
        check(Voice.validName(VOICE_NAME), "a 32-character name is a voice name");
        check(!Voice.validName("../../../../windows/system32/xx"), "a path is not");
        check(!Voice.validName("abc"), "nor a short one");
        java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream();
        Voice.writeWav(o, new byte[] {1, 0, 2, 0});
        byte[] wav = o.toByteArray();
        eq(wav.length, 48, "a WAV header of 44 bytes and the samples");
        eq(new String(wav, 0, 4, Protocol.UTF8), "RIFF", "RIFF");
        eq(wav[24] & 0xFF | (wav[25] & 0xFF) << 8, 16000, "16 kHz");
        eq(StateServer.handle("voice play ../x", new boolean[] {false}, new java.util.HashSet<String>(),
                new boolean[] {false}), "error: not a voice message name", "voice play checks the name");
        eq(StateServer.handle("voice record", new boolean[] {false}, new java.util.HashSet<String>(),
                new boolean[] {false}), "refused: send 'arm' first", "recording needs arm");
    }

    private static void voiceIsCleanedAndCutIntoMessages() throws Exception {
        int rate = Voice.RATE;
        // 1 s of silence, 2 s of a quiet 300 Hz "voice" (-30 dBFS), 1 s of silence
        short[] rec = new short[4 * rate];
        for (int i = rate; i < 3 * rate; i++) rec[i] = (short) (1000 * Math.sin(2 * Math.PI * 300 * i / rate));
        short[] c = Voice.clean(rec);
        check(c.length > 2 * rate && c.length < 2 * rate + 2 * Voice.MARGIN_FRAMES * Voice.FRAME + Voice.FRAME,
                "the silence before and after is cut, a little kept: " + c.length);
        double sum = 0;
        int peak = 0;
        for (short v : c) {
            sum += (double) v * v;
            peak = Math.max(peak, Math.abs(v));
        }
        double rms = Math.sqrt(sum / c.length);
        check(rms > 2500 && rms < 3600, "a quiet voice is brought up to an even level: " + rms);
        check(peak < 32767, "never clipped");
        eq(Voice.clean(new short[2 * rate]).length, 0, "nothing said: nothing to send");

        int[] cut = Voice.cuts(45 * rate);
        eq(cut.length - 1, 3, "45 s: three messages");
        eq(cut[1], 15 * rate, "of 15 s each, not 20 + 20 + 5");
        eq(cut[3], 45 * rate, "the last ends at the end");
        eq(Voice.cuts(10 * rate).length - 1, 1, "10 s: one message");
        check(cut[1] % Voice.FRAME == 0 && cut[2] % Voice.FRAME == 0, "cuts fall on frames");

        Voice.Encoder same = new Voice.Encoder() {
            public byte[] frame(short[] pcm) {
                return new byte[80];
            }
        };
        byte[] m = Voice.message(c, 0, c.length, same);
        eq(m[0], (byte) Voice.RATE_CODE, "the file says mono 16 kHz");
        eq(m[1] & 0xFF, 80, "and the frame length");
        eq(Voice.frames(m).size(), (c.length + Voice.FRAME - 1) / Voice.FRAME, "every frame in it");
        Voice.Encoder uneven = new Voice.Encoder() {
            int n;

            public byte[] frame(short[] pcm) {
                return new byte[n++ == 3 ? 79 : 80];
            }
        };
        check(Voice.message(c, 0, c.length, uneven) == null, "frames of different sizes aren't sent");
    }

    /**
     * IN op=55 as the game's own reader takes it apart (game.N.P): 37, the time (8), the message id
     * (4), the channel byte, 2 more bytes when the channel has flag 32, the room (4) when
     * (channel & 31) >= 15, the sender's id (4), then "name\ntext".
     */
    private static byte[] chatLine(int channel, int sender, String name, String text) {
        int b = channel;
        int extra = (b & 32) == 32 ? 2 : 0;
        if (extra > 0) b -= 32;
        int room = (b & 31) >= 15 ? 4 : 0;
        byte[] head = new byte[14 + extra + room + 4];
        head[0] = 55;
        head[13] = (byte) channel;
        if (room > 0) head[14 + extra + 3] = 7;                // room 7
        int at = 14 + extra + room;
        head[at] = (byte) (sender >>> 24);
        head[at + 1] = (byte) (sender >>> 16);
        head[at + 2] = (byte) (sender >>> 8);
        head[at + 3] = (byte) sender;
        return concat(head, (name + "\n" + text).getBytes(Protocol.UTF8));
    }

    private static String lastChatName(String chat) {
        int i = chat.lastIndexOf("\"name\":\"");
        return i < 0 ? null : chat.substring(i + 8, chat.indexOf('"', i + 8));
    }

    private static void aChatSendersIdNeverJoinsTheirName() {
        // a sender id whose last bytes are letters or digits ('2' is 0x32, "22" 0x3232, 'a' 0x61, '_' 0x5f)
        int[][] cases = {{3, 0x00000132}, {0, 0x00003232}, {6, 0x00000561}, {9, 0x0000075F}, {12, 0x0000082D},
            {15, 0x00000932}, {18, 0x00000A41}, {3 + 32, 0x00000B32}};
        for (int[] c : cases) {
            GameChat.inbound(chatLine(c[0], c[1], "magoestelar", "vete a escuchar musica feo persi"));
            String chat = GameChat.since(0, 0);
            eq(lastChatName(chat), "magoestelar", "channel " + c[0] + ", sender id 0x" + Integer.toHexString(c[1])
                    + ": the name alone");
            check(chat.endsWith("\"text\":\"vete a escuchar musica feo persi\"}]}") || chat.contains(
                    "\"name\":\"magoestelar\",\"text\":\"vete a escuchar musica feo persi\""), "and the text after it");
        }
        GameChat.inbound(chatLine(3, 0x00000132, "2Fast4u", "hi"));       // a name that starts with a number
        eq(lastChatName(GameChat.since(0, 0)), "2Fast4u", "a name beginning with digits keeps them");
        GameChat.inbound(chatLine(3, 0x00000100, "Ali", "hello"));
        eq(lastChatName(GameChat.since(0, 0)), "Ali", "a sender id with no letter in it, as before");
        byte[] voice = chatLine(12 + Voice.FLAG, 0x00000932, "magoestelar", VOICE_NAME);
        GameChat.inbound(concat(voice, new byte[] {1, 2, 10, 10}));
        eq(lastChatName(GameChat.since(0, 0)), "magoestelar", "a voice line's name, without the sender's id");
        GameChat.inbound(chatLine(15, 0x00000932, "Ali", "salut"));
        check(GameChat.since(0, 0).contains("\"name\":\"Ali\",\"text\":\"salut\",\"room\":7}"),
                "an international line keeps its room");
        GameChat.inbound(chatLine(18, 0x00000932, "Ali", "yo"));
        check(GameChat.since(0, 0).contains("\"text\":\"yo\",\"room\":7}"), "a private-channel line keeps its room");
        GameChat.inbound(chatLine(3, 0x00000932, "Ali", "gang"));
        check(GameChat.since(0, 0).contains("\"text\":\"gang\"}"), "a gang line has no room");
        check(GameChat.since(0, 0).endsWith("],\"rooms\":[]}"), "no joined room without a game");
    }

    private static void voiceMessagesArriveWithTheirName() {
        byte[] head = new byte[18];
        head[0] = 55;
        head[13] = (byte) (12 + Voice.FLAG);                   // team (4, arriving as 12), a voice line
        head[17] = 9;                                          // the sender
        byte[] line = concat(head, "Ali\n".getBytes(Protocol.UTF8), VOICE_NAME.getBytes(Protocol.UTF8),
                new byte[] {1, 2, 10, 10});
        GameChat.inbound(line);
        String chat = GameChat.since(0, 0);
        check(chat.contains("\"channel\":12,\"name\":\"Ali\",\"text\":\"\",\"voice\":\"" + VOICE_NAME + "\""),
                "a voice line on a channel: " + chat);

        byte[] pm = new byte[21];
        pm[0] = 56;
        pm[17] = (byte) 0xFF;                                  // the sender's id negated: -2
        pm[18] = (byte) 0xFF;
        pm[19] = (byte) 0xFF;
        pm[20] = (byte) 0xFE;
        PrivateChat.inbound(concat(pm, "Bob\n".getBytes(Protocol.UTF8), VOICE_NAME.getBytes(Protocol.UTF8),
                new byte[] {1, 1, 0}));
        String pms = PrivateChat.since(0);
        check(pms.contains("\"id\":2,\"name\":\"Bob\",\"text\":\"\",\"voice\":\"" + VOICE_NAME + "\""),
                "a voice private message: " + pms);

        byte[] mine = concat(new byte[] {25, (byte) Voice.PRIVATE_OUT, 0, 0, 0, 2}, VOICE_NAME.getBytes(Protocol.UTF8),
                new byte[] {1, 1, 0});
        PrivateChat.outbound(mine);
        check(PrivateChat.since(0).contains("\"mine\":true,\"voice\":\"" + VOICE_NAME + "\""),
                "our own voice message shows too");
    }

    // ---------------------------------------------------------------- helpers
    /** IN op=51: hp, mp, then the buff and debuff bytes (-1 leaves one off). */
    private static byte[] answer(int hp, int mp, int buffs, int debuffs) {
        byte[] head = concat(new byte[] {51}, Ask.packet(0, hp), Ask.packet(0, mp));
        byte[] m = new byte[] {51, head[2], head[3], head[4], head[5], head[7], head[8], head[9], head[10]};
        if (buffs >= 0) m = concat(m, new byte[] {(byte) buffs});
        if (debuffs >= 0) m = concat(m, new byte[] {(byte) debuffs});
        return m;
    }

    private static byte[] concat(byte[]... parts) {
        int n = 0;
        for (byte[] p : parts) n += p.length;
        byte[] out = new byte[n];
        int at = 0;
        for (byte[] p : parts) {
            System.arraycopy(p, 0, out, at, p.length);
            at += p.length;
        }
        return out;
    }

    /** Another player's cast carries its targets and their HP after it (agent 44): a monster that
     *  someone else has started on is known at once. One struck to 0 is a death as before. */
    private static void everyCastSaysWhomItStruck(Map<String, String> contract) {
        String text = contract.get("cast_packet").replace("\\r", "\r").replace("\\n", "\n");
        byte[] body = text.getBytes(Protocol.UTF8);
        byte[] m = new byte[body.length + 1];
        m[0] = 41;
        System.arraycopy(body, 0, m, 1, body.length);
        long before = System.currentTimeMillis() - 1;
        World.inbound(m);
        String got = World.casts(before);
        check(got.contains("\"caster\":4152,\"seq\":7,\"skill\":\"Mind Whip\""), "the cast is read: " + got);
        check(got.contains("\"targets\":" + contract.get("cast_targets")), "with its targets: " + got);
        check(!got.contains("\"hits\""), "and no hits section, which this packet doesn't have: " + got);
        check(got.contains("[-6,"), "the one struck to 0 died: " + got);
        check(World.castSince(4152, before), "a held corpse cast sees its caster's cast come back");
        check(!World.castSince(4153, before), "not someone else's");
        check(!World.castSince(4152, System.currentTimeMillis() + 1000), "nor one from before it started");
        check(World.castSince(4152, before, "Mind Whip"), "the held skill's own cast ends a hold");
        check(!World.castSince(4152, before, "Draw Blood"),
                "another skill of ours doesn't (the last shots of a fight come back after the kill)");
        check(!World.castSince(4152, before, "Whip"), "nor a name that only ends the same way");
        World.inbound(op41("4152,9,Level 2 Draw Blood\n-6,-1\r\n0\r\n0"));
        check(World.castSince(4152, before, "Draw Blood"), "a ranked name of the skill counts");
        eq(World.targets(new String[] {"4152,8,Buff\n4152,64200"}), null, "a cast with no target line has none");
    }

    /** After the game's connection drops, the game keeps showing its world: our character counts
     *  as gone once the connection has stayed closed CLOSED_GRACE_MS, so the bot reconnects. */
    private static void aClosedConnectionMeansOurCharacterIsGone() throws Exception {
        Memory.resetConnection();
        Memory.requireConnection(1000L, false);           // never up in this game: no verdict
        Memory.requireConnection(99000L, false);
        Memory.requireConnection(100000L, true);
        Memory.requireConnection(101000L, false);         // closed: still inside the grace
        Memory.requireConnection(105999L, false);
        boolean gone = false;
        try {
            Memory.requireConnection(106000L, false);
        } catch (Memory.Unavailable e) {
            gone = e.getMessage().startsWith("noworld:");
        }
        check(gone, "a connection closed for 5 s means our character is gone (noworld)");
        Memory.requireConnection(107000L, true);          // reconnected
        Memory.requireConnection(108000L, false);
        Memory.resetConnection();
    }

    /** IN op=1, one signed byte: why the server ends the connection (-11: logged in elsewhere). */
    private static void theServersReasonForEndingTheConnectionIsKept() throws Exception {
        Kicked.forget();
        check(Kicked.at() == 0L && Kicked.reason(false) == 0, "nothing said: no reason");
        World.inbound(new byte[] {1, -11});
        long at = Kicked.at();
        check(at > 0L && Kicked.reason(false) == -11, "logged in elsewhere, however late it is asked");
        check(Kicked.reason(true) == 0, "connected again: no reason");
        Memory.resetConnection();
        Memory.requireConnection(at + 1000L, true);
        check(Kicked.reason(false) == -11, "the channel closes a moment after the word");
        Memory.requireConnection(at + Kicked.OVER_MS + 1L, true);
        check(Kicked.reason(false) == 0, "still up later: another connection, and the word is over");
        Memory.resetConnection();
        World.inbound(new byte[] {1, -11});
        World.inbound(new byte[] {1, -12});
        check(Kicked.reason(false) == -12, "the newest reason counts");
        World.inbound(new byte[] {1, 'b', 'y', 'e'});
        check(Kicked.reason(false) == 0, "a text of the server's is no reason");
        World.inbound(new byte[] {1, -11});
        World.inbound(new byte[] {6, 0, 1, 0, 1, 1, 1, 'M', 'a', 'p'});
        check(Kicked.reason(false) == 0, "in a world again: forgotten");
        check(Kicked.json().startsWith("{\"ok\":true,\"code\":"), "the answer to `kicked`: " + Kicked.json());
    }

    static final class Address {
        final String a;
        final int b;
        Address(String host, int port) { a = host; b = port; }
    }

    static final class ServerList {
        final java.util.ArrayList<Object> b = new java.util.ArrayList<Object>();
        final java.util.HashMap<Object, Object> c = new java.util.HashMap<Object, Object>();
        int d;
    }

    /** The chosen server's addresses, as the game takes them, and whether one answers. */
    private static void theServerIsAskedForBeforeTheGameConnects() throws Exception {
        java.net.ServerSocket open = new java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1"));
        java.net.InetSocketAddress there = java.net.InetSocketAddress.createUnresolved("127.0.0.1", open.getLocalPort());
        check(AutomaticLogin.answers(there, 2000), "a server that listens");
        open.close();
        check(!AutomaticLogin.answers(there, 2000), "one that is away");
        check(!AutomaticLogin.answers(java.net.InetSocketAddress.createUnresolved("no.such.host.invalid", 1), 500),
                "no address for its name");
        ServerList list = new ServerList();
        for (int id = 1; id <= 2; id++) {
            java.util.TreeMap<Object, Object> groups = new java.util.TreeMap<Object, Object>();
            groups.put(1, new java.util.ArrayList<Object>(java.util.Arrays.asList(new Address("s" + id, 8760 + id))));
            groups.put(2, new java.util.ArrayList<Object>(java.util.Arrays.asList(new Address("relay" + id, 9))));
            list.c.put(id, groups);
            list.b.add(new ServerRow(id, "server " + id));
        }
        list.d = 1;
        eq(AutomaticLogin.addresses(list).toString().contains("s1") && AutomaticLogin.addresses(list).size() == 2, true,
                "the chosen server's, the relays after it");
        list.d = 99;
        check(AutomaticLogin.addresses(list).get(0).getHostString().equals("s2"), "not chosen: the last one, as the game");
        check(AutomaticLogin.addresses(null).isEmpty() && AutomaticLogin.addresses("x").isEmpty(), "unreadable: none");
        check(!AutomaticLogin.isLeftBehind(null) && !AutomaticLogin.isLeftBehind("me"), "nobody left behind");
    }

    /** A connection, as DeadLinks asks it. */
    public static final class Line {
        boolean up = true;

        public boolean isActive() {
            return up;
        }

        public Object close() {
            up = false;
            return this;
        }
    }

    /** How long since anything came from the server: its one-byte sign of life counts too. */
    private static void theServersSilenceIsMeasured() throws Exception {
        long before = System.currentTimeMillis();
        World.inbound(new byte[] {101});
        check(World.quiet(System.currentTimeMillis()) <= System.currentTimeMillis() - before, "just heard");
        check(World.quiet(System.currentTimeMillis() + 90000L) >= 90000L, "then silent for a while");
        check(World.quiet(before - 5000L) == 0L, "a clock set back is no negative silence");
        World.inbound(new byte[] {101});
        long unanswered = World.answered(System.currentTimeMillis() + 60000L);
        check(unanswered == -1L || unanswered >= 60000L, "a sign of life is no answer");
        World.inbound(new byte[] {51, 0, 0, 0, 9, 0, 0, 0, 9});
        check(World.answered(System.currentTimeMillis()) < 5000L, "someone's HP and MP is one");
        check(World.answered(System.currentTimeMillis() + 90000L) >= 90000L, "then none for a while");
        eq(AutomaticLogin.endDead(), "refused: the server answers", "a live connection is never ended");
        World.forgetAnswers();
        eq(World.answered(System.currentTimeMillis()), -1L, "a new connection has answered nothing yet");
        check(AutomaticLogin.endDead().startsWith("refused: the server hasn't"), "nor is that one ended");
        Line mine = new Line(), forgotten = new Line(), shut = new Line();
        shut.up = false;
        java.util.List<Object> lines = new java.util.ArrayList<Object>(java.util.Arrays.asList(mine, forgotten, shut));
        eq(ChannelHunter.closeForgotten(lines, mine), 1, "only the connection the game forgot");
        check(mine.up && !forgotten.up, "never the one in use");
        eq(AutomaticLogin.serverNumbered("s2") * 10 + AutomaticLogin.serverNumbered(""), 20, "the server by its name");
        eq(Kicked.text("\001Server  is\r\nrestarting".getBytes("GBK")), "\"Server is restarting\"", "its own words");
        check(Memory.notices().contains("error"), "no game: an error, never a throw");
    }

    /** What `reconnect` does to the sign-in screen, and the game's own reconnect it keeps out of. */
    private static void aReconnectStartsFromTheSignInFormAndAlone() {
        int[] message = {2, 0, -1, -1};
        AutomaticLogin.signInForm(message);
        check(java.util.Arrays.equals(message, new int[] {2, -1, -1, -1}), "the message over it closed, no Enter");
        int[] playing = {3, 999, -1, -1};
        AutomaticLogin.signInForm(playing);
        check(playing[1] == -1 && playing[0] == 3, "or the dropped game left for the form");
        StackTraceElement[] byHand = {new StackTraceElement("game.w", "<init>", null, 1),
                new StackTraceElement("game.Win", "a", null, 1), new StackTraceElement("game.bU", "run", null, 1)};
        check(AutomaticLogin.connecting("Thread-12", byHand), "the player's own login, the key thread waiting in it");
        check(!AutomaticLogin.connecting("Uncle Farmer reconnect", byHand), "ours is none of theirs");
        check(!AutomaticLogin.connecting("Thread-12", new StackTraceElement[] {
                new StackTraceElement("game.w", "a", null, 1)}), "nor is anything else of that class");
        check(AutomaticLogin.reconnecting(new StackTraceElement[] {
                new StackTraceElement("game.w", "<init>", null, 1),
                new StackTraceElement("game.o", "exceptionCaught", null, 1)}), "the game connects by itself");
        check(!AutomaticLogin.reconnecting(new StackTraceElement[] {
                new StackTraceElement("game.w", "<init>", null, 1),
                new StackTraceElement("game.o", "decode", null, 1)}), "a login or a packet isn't that");
    }

    /** IN op=42 sets an entity's HP outside a cast (damage over time): id, HP now, the change, a
     *  sound, one more short. A monster a tick takes to 0 has no "id,0" line in op=41, so this is
     *  the only word of its death (a packet of a live night: 2a ffffffde 00000000 fffffc8e 30e3 36c8). */
    private static void aTickToZeroIsADeath() {
        long before = System.currentTimeMillis() - 1;
        World.inbound(op42(-934, 882, -500, 12515, 14024));
        check(!World.casts(before).contains("[-934,"), "a tick that leaves it HP is no death");
        World.inbound(op42(-934, 0, -882, 12515, 14024));
        String got = World.casts(before);
        check(got.contains("[-934,"), "a tick that takes a monster to 0 HP is a death: " + got);
        World.inbound(op42(4934, 0, -100, 0, 0));
        check(!World.casts(before).contains("[4934,"), "a player at 0 HP is no kill");
        World.inbound(new byte[] {42, -1, -1, -4, 89, 0, 0, 0, 0});          // id -935, HP 0, nothing after
        check(World.casts(before).contains("[-935,"), "the short form with only the HP counts too");
        World.inbound(new byte[] {42, -1, -1, -4, 87});                      // cut off
        got = World.casts(before);
        check(!got.contains("[-937,"), "a message cut off says nothing: " + got);
    }

    private static void theDungeonReportIsReadAsTheGameReadsIt() {
        // Laid out as a recorded five-player Demon Cave report (2026-11-17), two players here.
        java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(256);
        b.put((byte) 66).put((byte) 7).putShort((short) 0x0402)
         .putShort((short) 0).putShort((short) 0).putShort((short) 0).putShort((short) 58);
        reportRow(b, 2001, 3 * 2 + 1, 79, 34, 12286925, 0, 188265);
        reportRow(b, 2002, 7 * 2 + 2, 79, 24, 7965187, 2207812, 843962);
        b.putInt(0).put("Demon  Cave,Demon  Cave floor 13,First,Second".getBytes(java.nio.charset.Charset.forName("GBK")));
        byte[] m = java.util.Arrays.copyOf(b.array(), b.position());
        Report.forget();
        check(Report.since(0L).equals("{}"), "no report yet: " + Report.since(0L));
        long before = System.currentTimeMillis() - 1;
        World.inbound(m);
        String got = Report.since(before);
        check(got.contains("\"total_kills\":58") && got.contains("\"place\":\"Demon  Cave\"")
              && got.contains("\"part\":\"Demon  Cave floor 13\""), "the head and the place: " + got);
        check(got.contains("{\"id\":2001,\"class\":3,\"female\":false,\"level\":79,\"kills\":34,\"damage\":12286925"),
              "the first row: " + got);
        check(got.contains("\"highest_area_hit\":188265,\"highest_heal\":0,\"highest_area_heal\":0,\"name\":\"First\"}"),
              "the first row's highest hits and its name: " + got);
        check(got.contains("\"id\":2002,\"class\":7,\"female\":true") && got.contains("\"healing\":2207812")
              && got.contains("\"name\":\"Second\""), "the second row: " + got);
        check(Report.since(System.currentTimeMillis() + 1000).equals("{}"), "nothing newer than asked");
        World.inbound(java.util.Arrays.copyOf(m, 40));                  // cut off inside a row
        check(Report.since(before).equals(got), "a cut-off report changes nothing");
        Report.forget();
    }

    private static void reportRow(java.nio.ByteBuffer b, int id, int cs, int level, int kills, int damage,
                                  int healing, int areaHit) {
        b.putInt(id).putShort((short) cs).put((byte) level).putShort((short) 0).putShort((short) 0)
         .putShort((short) 0).putShort((short) kills).putInt(damage).putInt(healing)
         .putShort((short) 0).putShort((short) 0).putShort((short) 0).putShort((short) 0).putShort((short) 0)
         .putInt(areaHit / 2).putInt(areaHit).putInt(0).putInt(0);
    }

    private static byte[] op42(int id, int hp, int change, int sound, int extra) {
        java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(17);
        b.put((byte) 42).putInt(id).putInt(hp).putInt(change).putShort((short) sound).putShort((short) extra);
        return b.array();
    }

    private static byte[] op41(String text) {
        byte[] body = text.getBytes(Protocol.UTF8);
        byte[] m = new byte[body.length + 1];
        m[0] = 41;
        System.arraycopy(body, 0, m, 1, body.length);
        return m;
    }

    /** The profession key's corpse rules (game.i.a, javap 2026-11-11): exactly 0 HP, within 20 tiles. */
    private static void corpseSkillsTakeOnlyAFreshCorpseInReach() {
        eq(String.valueOf(Memory.corpseCheck(0, 3.0)), "null", "a fresh corpse close by");
        eq(String.valueOf(Memory.corpseCheck(0, 4.5)), "null", "a fresh corpse at the edge of harvesting range");
        eq(Memory.corpseCheck(0, 4.6), "is too far to harvest from here",
                "past it: the server answers nothing from there (live 2026-11-12: 1.1-4.5 tiles)");
        eq(Memory.corpseCheck(0, 20.5), "is out of reach", "past 20 tiles");
        eq(Memory.corpseCheck(1, 3.0), "is alive", "a monster still alive");
        eq(Memory.corpseCheck(-1, 3.0), "is no fresh corpse (harvested or dried)", "the game's other dead state");
        eq(Memory.corpseCheck(-2, 3.0), "is no fresh corpse (harvested or dried)", "and the third");
        check(Act.castMethod(Object.class) == null, "no cast method on a class without one");
    }

    /** A stand-in for game.i with the cast method (world.a(ISIZ)) and the attack keys' release. */
    static final class CastWorld {
        final java.util.List<String> calls = java.util.Collections.synchronizedList(new java.util.ArrayList<String>());
        void a(int target, short skill, int pk, boolean stand) { calls.add("cast " + target); if (stand) calls.add("standing"); }
        void a(long delay) { calls.add("up"); }
        void a(int s, boolean sus, boolean lk, long delay) { calls.add("down " + s); }
        int count(String what) {
            int n = 0;
            synchronized (calls) {
                for (String c : calls) if (c.equals(what)) n++;
            }
            return n;
        }
    }

    /** Live night 2026-11-12: one cast and no release left the "attacking" bit up, and every walk
     *  failed. A held cast is sent again until a reason comes, then let go exactly once. */
    private static void aCorpseCastIsHeldLikeTheKeyAndAlwaysLetGo() throws Exception {
        java.lang.reflect.Method down = Act.castMethod(CastWorld.class);
        java.lang.reflect.Method up = Act.releaseMethod(CastWorld.class);
        check(down != null && up != null, "the cast method and the release are found by their shapes");

        final CastWorld answered = new CastWorld();
        Act.hold(answered, down, up, -7, (short) 21, 0, Act.CAST_STANDING, 10L, 2000L, new Act.StillOn() {
            @Override
            public String why() {
                return answered.count("cast -7") >= 3 ? "cast" : null;
            }
        });
        eq(answered.count("cast -7"), 1, "the first cast goes out before the command answers");
        Thread.sleep(300L);
        eq(answered.count("cast -7"), 3, "sent again until our cast came back");
        eq(answered.count("up"), 1, "then the key is let go, once");
        eq(answered.count("standing"), answered.count("cast -7"), "every send casts standing: no walk to the corpse");
        eq(String.valueOf(answered.calls.get(answered.calls.size() - 1)), "up", "and nothing is sent after it");

        CastWorld unanswered = new CastWorld();
        Act.hold(unanswered, down, up, -8, (short) 21, 0, false, 10L, 100L, new Act.StillOn() {
            @Override
            public String why() {
                return null;
            }
        });
        Thread.sleep(400L);
        check(unanswered.count("cast -8") >= 3, "a cast never answered is held for the whole hold");
        eq(unanswered.count("up"), 1, "and still let go when the hold is up");

        CastWorld fight = new CastWorld();
        Act.hold(fight, down, up, -9, (short) 21, 0, false, 10L, 5000L, new Act.StillOn() {
            @Override
            public String why() {
                return null;
            }
        });
        Act.press(fight, 2, false, false, 20L);
        Thread.sleep(200L);
        int sent = fight.count("cast -9");
        Thread.sleep(100L);
        eq(fight.count("cast -9"), sent, "an attack key press ends the held cast");
        eq(fight.count("up"), 1, "with the press's own release only");

        CastWorld again = new CastWorld();
        Act.hold(again, down, up, -10, (short) 21, 0, false, 10L, 5000L, new Act.StillOn() {
            @Override
            public String why() {
                return null;
            }
        });
        Act.endCast(true);
        Act.endCast(true);
        Thread.sleep(100L);
        eq(again.count("up"), 1, "ending a held cast twice lets go once");
    }

    /** IN op=17 lists the profession skills as "id,rank,name"; the client drops the rank (agent 49). */
    private static void professionRanksAreKeptFromTheLoginList() {
        byte[] body = "\n21,5,Draw Blood\n13,3,Fishing\n1,0,Snuggle".getBytes(Protocol.UTF8);
        byte[] m = new byte[body.length + 1];
        m[0] = 17;
        System.arraycopy(body, 0, m, 1, body.length);
        World.inbound(m);
        StringBuilder sb = new StringBuilder();
        Profession.json(sb);
        eq(sb.toString(), "{\"21\":5,\"13\":3,\"1\":0}", "each skill's rank, by its id");
        World.inbound(new byte[] {17, 'x', ','});
        sb.setLength(0);
        Profession.json(sb);
        eq(sb.toString(), "{\"21\":5,\"13\":3,\"1\":0}", "a list with no skill in it changes nothing");
    }

    /** Stand-ins for game.i: the one method of the attack keys' shape is found whatever its name. */
    static final class OneShape {
        int slot;
        boolean sustain;
        boolean lock;
        void q(int a, boolean b) { }
        void zz(int s, boolean sus, boolean lk, long delay) { slot = s; sustain = sus; lock = lk; }
    }

    static final class TwoShapes {
        void a(int s, boolean b, boolean c, long d) { }
        void b(int s, boolean b, boolean c, long d) { }
    }

    private static void theAttackKeyMethodIsFoundByItsShape() throws Exception {
        java.lang.reflect.Method m = Act.pressMethod(OneShape.class);
        eq(m == null ? null : m.getName(), "zz", "found by its parameters");
        OneShape w = new OneShape();
        m.invoke(w, 12, true, false, 0L);
        check(w.slot == 12 && w.sustain && !w.lock, "and called the way game.Win calls it");
        eq(Act.pressMethod(TwoShapes.class), null, "two of that shape: neither is guessed");
    }

    /** A stand-in for game.i with both halves of an attack key: down (slot) and up (release). */
    static final class KeyWorld {
        final java.util.List<String> calls = java.util.Collections.synchronizedList(new java.util.ArrayList<String>());
        void a(int s, boolean sus, boolean lk, long delay) { calls.add("down " + s); }
        void a(long delay) { calls.add("up"); }
        void b(int other) { }
    }

    private static void aSlotPressIsLetGoLikeAKey() throws Exception {
        KeyWorld w = new KeyWorld();
        eq(Act.press(w, 3, false, false, 20L), "pressed 3", "a slot press answers as before");
        eq(String.valueOf(w.calls), "[down 3]", "key down first, the release waits a key's hold");
        Thread.sleep(200L);
        eq(String.valueOf(w.calls), "[down 3, up]", "then the key comes back up, or the game thinks it is held");
        KeyWorld quick = new KeyWorld();
        Act.press(quick, 1, false, false, 100L);
        Act.press(quick, 2, false, false, 100L);
        Thread.sleep(400L);
        eq(String.valueOf(quick.calls), "[down 1, down 2, up]", "a press before the last let go takes its release over");
        eq(Act.releaseMethod(OneShape.class), null, "no release of that shape: not guessed");
    }

    // ---------------------------------------------------------------- patches of game classes

    /**
     * A stand-in for the game's voice player (game.ac), with its bug: a message whose rate differs
     * from the last opens its line at the last rate, then keeps the new one. `opened` stands for
     * the line's rate; nothing is played.
     */
    public static final class PlayerStandIn {
        public int rate = 16000;
        public float opened = 16000;
        public int decodedAt;
        public int frames;

        public synchronized void a(byte[] sound, float x, float y) {
            int channels = sound[0] / 10 + 1;
            int code = sound[0] % 10;
            int r = code == 0 ? 8000 : code == 1 ? 16000 : code == 2 ? 24000 : 48000;
            int frame = 255 & sound[1];
            if (r != rate) {
                javax.sound.sampled.AudioFormat f = new javax.sound.sampled.AudioFormat(
                        javax.sound.sampled.AudioFormat.Encoding.PCM_SIGNED, rate, 16, 2, 4, rate, false);
                try {
                    opened = f.getSampleRate();
                } catch (RuntimeException e) {
                    return;
                }
                rate = r;
            }
            decodedAt = rate * channels;
            for (int i = 2; i < sound.length; i += frame) frames++;
        }
    }

    /** PlayerStandIn as the agent changes it when the game loads it, in a loader of its own. */
    private static Object mendedPlayer() throws Exception {
        final String name = PlayerStandIn.class.getName();
        final byte[] mended = VoicePlayer.patch(classBytes("AgentTests$PlayerStandIn.class"));
        check(mended != null, "the stand-in is recognised as the voice player");
        check(VoicePlayer.patch(mended) == null, "and a mended player is left alone");
        ClassLoader loader = new ClassLoader(AgentTests.class.getClassLoader()) {
            @Override
            protected Class<?> loadClass(String n, boolean resolve) throws ClassNotFoundException {
                if (n.equals(name)) {
                    Class<?> c = findLoadedClass(n);
                    return c != null ? c : defineClass(n, mended, 0, mended.length);
                }
                return super.loadClass(n, resolve);
            }
        };
        return loader.loadClass(name).getConstructor().newInstance();     // the JVM verifies it here
    }

    private static byte[] classBytes(String resource) throws Exception {
        java.io.InputStream in = AgentTests.class.getResourceAsStream(resource);
        java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        for (int n; (n = in.read(buf)) > 0; ) bo.write(buf, 0, n);
        in.close();
        return bo.toByteArray();
    }

    private static void play(Object player, byte[] sound) throws Exception {
        player.getClass().getMethod("a", byte[].class, float.class, float.class).invoke(player, sound, 0f, 0f);
    }

    private static Object field(Object o, String name) throws Exception {
        return o.getClass().getField(name).get(o);
    }

    private static void theVoicePlayerOpensEachMessageAtItsOwnRate() throws Exception {
        byte[] at8k = {0, 2, 9, 9, 9, 9};
        byte[] at16k = {1, 2, 9, 9, 9, 9};
        PlayerStandIn game = new PlayerStandIn();
        game.a(at8k, 0f, 0f);
        game.a(at16k, 0f, 0f);
        eq(game.opened, 8000f, "the game as it is: after an 8 kHz message, 16 kHz plays on an 8 kHz line");

        Object mended = mendedPlayer();
        play(mended, at8k);
        eq(field(mended, "opened"), 8000f, "mended: an 8 kHz message gets an 8 kHz line");
        play(mended, at16k);
        eq(field(mended, "opened"), 16000f, "and the next 16 kHz message a 16 kHz line again");
        eq(field(mended, "decodedAt"), 16000, "decoded at its own rate");
        eq(field(mended, "frames"), 4, "every frame of both played");
    }

    private static void theVoiceFixCanBeSwitchedOff() throws Exception {
        byte[] at8k = {0, 2, 9, 9, 9, 9};
        byte[] at16k = {1, 2, 9, 9, 9, 9};
        Object p = mendedPlayer();
        java.lang.reflect.Field off = p.getClass().getField(VoicePlayer.FIELD);
        eq(off.getBoolean(null), false, "a game starts with the fix on");
        off.setBoolean(null, true);
        play(p, at8k);
        play(p, at16k);
        eq(field(p, "opened"), 8000f, "switched off: the game's own player, deep voice and all");
        eq(field(p, "frames"), 4, "and it still plays every frame");
        off.setBoolean(null, false);
        play(p, at8k);
        play(p, at16k);
        eq(field(p, "opened"), 16000f, "switched on again: each message at its own rate");
        play(p, new byte[] {0, 0, 0, 0});
        eq(field(p, "frames"), 8, "and a half-read file skipped again");
    }

    private static void theVoicePlayerSkipsAHalfReadFile() throws Exception {
        Object mended = mendedPlayer();
        play(mended, null);
        play(mended, new byte[0]);
        play(mended, new byte[] {1, 40});
        play(mended, new byte[] {0, 0, 0, 0, 0, 0});           // read while the other game rewrote it
        play(mended, new byte[] {121, 111, 5, 5});             // not mono or stereo
        play(mended, new byte[] {-3, 40, 5, 5});
        eq(field(mended, "rate"), 16000, "none of them changes the player's rate");
        eq(field(mended, "frames"), 0, "and none is played");
        play(mended, new byte[] {11, (byte) 200, 5, 5});       // stereo, a frame length over 127
        eq(field(mended, "frames"), 1, "a real message still plays");
    }

    /** The rate fix on the game's own bytes (javap of game.ac, 2026-10-29): `iload_3` holds the
     *  new rate, field #31 the old one; the block opens the line and stores the new rate. */
    private static void theVoicePlayerRateFixMatchesTheGamesCode() {
        byte[] c = {
            0x1D, 0x2A, (byte) 0xB4, 0x00, 0x1F, (byte) 0x9F, 0x00, 0x12,  // iload_3; aload_0; getfield c; if_icmpeq 23
            0x2A, (byte) 0xB4, 0x00, 0x1F, (byte) 0x86,                    // aload_0; getfield c; i2f   (sample rate)
            0x2A, (byte) 0xB4, 0x00, 0x1F, (byte) 0x86,                    // aload_0; getfield c; i2f   (frame rate)
            0x2A, 0x1D, (byte) 0xB5, 0x00, 0x1F,                           // aload_0; iload_3; putfield c
            0x2A, (byte) 0xB4, 0x00, 0x1F, 0x00, 0x00, 0x00, 0x00,         // after the block: the decoder's rate
        };
        check(VoicePlayer.openAtNewRate(c, 0, c.length), "the game's rate test is found");
        eq(String.format("%02x%02x%02x%02x %02x%02x%02x%02x", c[8], c[9], c[10], c[11], c[13], c[14], c[15], c[16]),
                "1d000000 1d000000", "both reads of the old rate become the new rate");
        eq(String.format("%02x%02x%02x%02x", c[23], c[24], c[25], c[26]), "2ab4001f",
                "the field read after the block stays");
    }

    /** A stand-in for the game's sound engine (game.aT): its speak method of the known shape. */
    public static final class SpeechStandIn {
        public int spoken;

        public void a(int kind, String text, int b, float x, float y, int c) {
            switch (kind) {
                case 0: spoken++; break;
                case 5: spoken += 2; break;
                default: spoken += 3;
            }
        }
    }

    /** The game's key method as far as its check of the injected mark goes: javac writes the same
     *  `bipush 16; iand; bipush 16; if_icmpeq` for it as the game has (javap of game.Win, pc 480). */
    public static final class KeyStandIn {
        public static int taken;

        public static int a(int flags, int scan, int vk) {
            if ((flags & 16) != 16) {
                taken++;
                return 0;
            }
            return 1;
        }

        /** Another method of the same shape without the check: left alone. */
        public static int b(int x, int y, int z) {
            return x + y + z;
        }
    }

    /** Two checks in one class: not the class we know, so nothing is changed. */
    public static final class TwoChecksStandIn {
        public static int a(int flags, int scan, int vk) {
            return (flags & 16) != 16 ? 0 : 1;
        }

        public static int c(int flags, int scan, int vk) {
            return (flags & 16) != 16 ? 2 : 3;
        }
    }

    private static void keysFromOtherProgramsCountUntilSwitchedOff() throws Exception {
        final String name = KeyStandIn.class.getName();
        byte[] plain = classBytes("AgentTests$KeyStandIn.class");
        final byte[] switched = InjectedKeys.patch(plain);
        check(switched != null && switched != plain, "the check of the injected mark is found in the key method");
        check(InjectedKeys.patch(switched) == switched, "a class that already has the switch is left as it is");
        check(InjectedKeys.patch(classBytes("AgentTests$TwoChecksStandIn.class")) == null, "two checks: not the class we know");
        check(InjectedKeys.patch(classBytes("AgentTests$SpeechStandIn.class")) == null, "no such method: not the class");
        ClassLoader loader = new ClassLoader(AgentTests.class.getClassLoader()) {
            @Override
            protected Class<?> loadClass(String n, boolean resolve) throws ClassNotFoundException {
                if (n.equals(name)) {
                    Class<?> c = findLoadedClass(n);
                    return c != null ? c : defineClass(n, switched, 0, switched.length);
                }
                return super.loadClass(n, resolve);
            }
        };
        Class<?> c = loader.loadClass(name);       // verified as it is first used: a bad rewrite fails here
        java.lang.reflect.Method key = c.getMethod("a", int.class, int.class, int.class);
        java.lang.reflect.Field mask = c.getField(InjectedKeys.FIELD);
        java.lang.reflect.Field taken = c.getField("taken");
        eq(mask.getInt(null), 0, "the switch starts at: the keys other programs send count");
        eq(key.invoke(null, 0, 0x1E, 65), 0, "a key of the keyboard is taken");
        eq(key.invoke(null, 0x10, 0x1E, 65), 0, "a key another program sent is taken too");
        eq(key.invoke(null, 0x10 | 0x80, 0x1E, 65), 0, "... and its release");
        eq(taken.getInt(null), 3, "all three went into the method's own work");
        mask.setInt(null, InjectedKeys.INJECTED);
        eq(key.invoke(null, 0x10, 0x1E, 65), 1, "switched off: the injected key is dropped, as the game does");
        eq(key.invoke(null, 0x10 | 0x80, 0x1E, 65), 1, "... and its release");
        eq(key.invoke(null, 0, 0x1E, 65), 0, "a key of the keyboard still counts");
        eq(key.invoke(null, 0x80 | 0x01, 0x4B, 37), 0, "... with its other marks");
        eq(taken.getInt(null), 5, "only the keyboard's keys went on");
        mask.setInt(null, 0);
        eq(key.invoke(null, 0x10, 0x1E, 65), 0, "switched on again while it runs");
        eq(c.getMethod("b", int.class, int.class, int.class).invoke(null, 1, 2, 3), 6, "the other method is as it was");
    }

    private static void theSpeechSwitchStillSilences() throws Exception {
        final String name = SpeechStandIn.class.getName();
        final byte[] gated = SpeechSwitch.patch(classBytes("AgentTests$SpeechStandIn.class"));
        check(gated != null, "the speech switch finds the speak method");
        ClassLoader loader = new ClassLoader(AgentTests.class.getClassLoader()) {
            @Override
            protected Class<?> loadClass(String n, boolean resolve) throws ClassNotFoundException {
                if (n.equals(name)) {
                    Class<?> c = findLoadedClass(n);
                    return c != null ? c : defineClass(n, gated, 0, gated.length);
                }
                return super.loadClass(n, resolve);
            }
        };
        Class<?> c = loader.loadClass(name);
        Object o = c.getConstructor().newInstance();
        java.lang.reflect.Method speak = c.getMethod("a", int.class, String.class, int.class, float.class, float.class, int.class);
        speak.invoke(o, 5, "hi", 0, 0f, 0f, 0);
        eq(field(o, "spoken"), 2, "speaking: the method runs, its switch too");
        c.getField(SpeechSwitch.FIELD).setBoolean(null, true);
        speak.invoke(o, 0, "hi", 0, 0f, 0f, 0);
        eq(field(o, "spoken"), 2, "silenced: nothing is said");
        c.getField(SpeechSwitch.FIELD).setBoolean(null, false);
        speak.invoke(o, 7, "hi", 0, 0f, 0f, 0);
        eq(field(o, "spoken"), 5, "and speaking again");
    }

    /** The screen reader backend as far as its shape goes: one method that stops the reader, one that
     *  speaks. */
    public static final class ReaderStandIn {
        public int cancelled;
        public int spoken;

        public void a() {
            cancelled++;
        }

        public void a(String text) {
            spoken++;
        }
    }

    /** The same as an older agent left it: the first switch alone, in the field and in both methods. */
    public static final class OlderReaderStandIn {
        public static volatile boolean QUIET;
        public int cancelled;
        public int spoken;

        public void a() {
            if (QUIET) return;
            cancelled++;
        }

        public void a(String text) {
            if (QUIET) return;
            spoken++;
        }
    }

    /** The reader's "stop talking" held back on its own, whether the game is silenced or not, and added
     *  in front of the switch another agent put there. */
    private static void theReadersCancelCanBeHeldBack() throws Exception {
        final String name = ReaderStandIn.class.getName();
        final byte[] gated = SpeechSwitch.patch(classBytes("AgentTests$ReaderStandIn.class"), true);
        check(gated != null, "the screen reader is found");
        check(SpeechSwitch.patch(gated, true) == gated, "already switched: left as it is");
        readerHolds(patched(name, gated).loadClass(name).getConstructor().newInstance(), "a reader patched");
        String older = OlderReaderStandIn.class.getName();
        byte[] before = classBytes("AgentTests$OlderReaderStandIn.class");
        byte[] both = SpeechSwitch.patch(before, true);
        check(both != null && both != before, "the cancel switch goes in front of another agent's");
        readerHolds(patched(older, both).loadClass(older).getConstructor().newInstance(), "after an older agent");
    }

    private static void readerHolds(Object o, String what) throws Exception {
        java.lang.reflect.Method cancel = o.getClass().getMethod("a");
        java.lang.reflect.Method speak = o.getClass().getMethod("a", String.class);
        java.lang.reflect.Field quiet = o.getClass().getField(SpeechSwitch.FIELD);
        java.lang.reflect.Field noCut = o.getClass().getField(SpeechSwitch.NOCUT);
        cancel.invoke(o);
        speak.invoke(o, "hi");
        eq(field(o, "cancelled"), 1, what + ": as the game does, it cuts");
        noCut.setBoolean(null, true);
        cancel.invoke(o);
        speak.invoke(o, "hi");
        eq(field(o, "cancelled"), 1, what + ": held back, it no longer cuts");
        eq(field(o, "spoken"), 2, what + ": ... and still speaks");
        noCut.setBoolean(null, false);
        cancel.invoke(o);
        eq(field(o, "cancelled"), 2, what + ": let go again");
        quiet.setBoolean(null, true);
        cancel.invoke(o);
        speak.invoke(o, "hi");
        eq(field(o, "cancelled"), 2, what + ": silenced, nothing cuts");
        eq(field(o, "spoken"), 2, what + ": silenced, nothing is said");
        quiet.setBoolean(null, false);
    }

    /** The game's follow method as far as its shape goes: one boolean, an instance method that notes
     *  whom it follows in an int of its own and sets it back to 0 to stop. */
    public static final class FollowStandIn {
        public int walked;
        public int followed;
        public int target;

        public void a(boolean twice) {
            if (twice) {
                followed++;
                target = 7;
            } else {
                walked++;
                if (target != 0) target = 0;
            }
        }
    }

    /** A follow method with no such line: held back all the same. */
    public static final class BareFollowStandIn {
        public int walked;

        public void a(boolean twice) {
            walked++;
        }
    }

    /** A loader that gives the patched bytes for one class. */
    private static ClassLoader patched(final String name, final byte[] bytes) {
        return new ClassLoader(AgentTests.class.getClassLoader()) {
            @Override
            protected Class<?> loadClass(String n, boolean resolve) throws ClassNotFoundException {
                if (n.equals(name)) {
                    Class<?> c = findLoadedClass(n);
                    return c != null ? c : defineClass(n, bytes, 0, bytes.length);
                }
                return super.loadClass(n, resolve);
            }
        };
    }

    private static String follows(int count, boolean two) {
        return "{\"ok\":true,\"on\":true,\"count\":" + count + ",\"two\":" + two + ",\"moves\":"
                + Keys.playerMoves() + "}";
    }

    private static void theFollowKeyIsHeldBackForOneConnection() throws Exception {
        final String name = FollowStandIn.class.getName();
        final byte[] gated = PFollow.patch(classBytes("AgentTests$FollowStandIn.class"));
        check(gated != null, "the follow method is found");
        check(PFollow.patch(classBytes("AgentTests$SpeechStandIn.class")) == null, "no such method: left alone");
        ClassLoader loader = patched(name, gated);
        Object bot = new Object();
        Object other = new Object();
        check(PFollow.command("on", bot).startsWith("{\"ok\":false"), "no follow method seen yet: says so");
        String bare = BareFollowStandIn.class.getName();
        ClassLoader bareLoader = patched(bare, PFollow.patch(classBytes("AgentTests$BareFollowStandIn.class")));
        PFollow.found(bare, bareLoader);
        Class<?> plain = bareLoader.loadClass(bare);
        Object p = plain.getConstructor().newInstance();
        eq(PFollow.command("on", bot), follows(0, false), "held back without a follow to drop");
        plain.getMethod("a", boolean.class).invoke(p, false);
        eq(field(p, "walked"), 0, "... and counted instead");
        eq(PFollow.command("off", bot), "{\"ok\":true,\"on\":false,\"count\":1,\"two\":false,\"moves\":"
                + Keys.playerMoves() + "}", "given back");

        PFollow.found(name, loader);
        Class<?> c = loader.loadClass(name);
        Object o = c.getConstructor().newInstance();
        java.lang.reflect.Method follow = c.getMethod("a", boolean.class);
        follow.invoke(o, false);
        eq(field(o, "walked"), 1, "the game's own while nobody asked");
        follow.invoke(o, true);
        eq(field(o, "target"), 7, "a follow of the game's under way as the key is taken");
        eq(PFollow.command("on", bot), follows(0, false), "held back");
        eq(field(o, "target"), 7, "... which goes on until the key is pressed");
        follow.invoke(o, false);
        eq(field(o, "target"), 0, "a press ends it: no key would be left to do it");
        follow.invoke(o, true);
        eq(field(o, "walked"), 1, "held back: one press does nothing in the game");
        eq(field(o, "followed"), 1, "... nor two");
        eq(field(o, "target"), 0, "... and the game follows nobody");
        eq(PFollow.await(0, 5000), follows(2, true), "both noted");
        long before = System.currentTimeMillis();
        eq(PFollow.await(2, 60), follows(2, true), "no new press: the same");
        check(System.currentTimeMillis() - before >= 50, "it waited for one");
        PFollow.closed(other);
        eq(PFollow.command(null, other), follows(2, true), "another connection closing changes nothing");
        PFollow.closed(bot);
        follow.invoke(o, true);
        eq(field(o, "followed"), 2, "the bot's connection closed: the game's again");

        boolean[] armed = {false};
        boolean[] guarded = {false};
        java.util.Set<String> mine = new java.util.HashSet<String>();
        eq(StateServer.handle("pfollow on", armed, mine, guarded), "refused: send 'arm' first", "pfollow needs arm");
        eq(StateServer.handle("pfollow wait x 5", armed, mine, guarded), "bad number in: pfollow wait x 5", "bad wait");
        eq(StateServer.handle("pfollow maybe", armed, mine, guarded), "error: pfollow [on|off|wait <after> <ms>]",
                "no other word");
        check(StateServer.handle("pfollow wait 9 1", armed, mine, guarded).contains("\"count\":2"), "a wait is a read");

        armed[0] = true;
        Keys.GuardedKeys g = new Keys.GuardedKeys(new HashMap<Object, Object>());
        int moves = Keys.playerMoves();
        StateServer.handle("pfollow on w a s d", armed, mine, guarded);
        g.put(Integer.valueOf('W'), Long.valueOf(1L));
        eq(Keys.playerMoves(), moves + 1, "the keys named with it are counted");
        StateServer.handle("pfollow off", armed, mine, guarded);
        g.put(Integer.valueOf('S'), Long.valueOf(1L));
        eq(Keys.playerMoves(), moves + 1, "none once the key is the game's again");

        aClosedConnectionGivesTheFollowKeyBack(c);
    }

    /** The server itself: the connection that took the key goes away, the key is the game's again. */
    private static void aClosedConnectionGivesTheFollowKeyBack(Class<?> c) throws Exception {
        StateServer server = new StateServer("s3cret");
        java.net.ServerSocket listener = new java.net.ServerSocket(0, 8, java.net.InetAddress.getByName("127.0.0.1"));
        try {
            java.net.Socket client = new java.net.Socket(listener.getInetAddress(), listener.getLocalPort());
            check(server.handOff(listener.accept()), "a connection");
            client.setSoTimeout(3000);
            client.getOutputStream().write("auth s3cret\narm\npfollow on w a s d\n".getBytes(Protocol.UTF8));
            client.getOutputStream().flush();
            java.io.BufferedReader in = new java.io.BufferedReader(
                    new java.io.InputStreamReader(client.getInputStream(), Protocol.UTF8));
            eq(in.readLine(), "ok", "authenticated");
            eq(in.readLine(), "armed", "armed");
            check(in.readLine().contains("\"on\":true"), "the key asked for");
            check(c.getField("PF_ON").getBoolean(null), "held back for this connection");
            client.close();
            long end = System.currentTimeMillis() + 3000;
            while (c.getField("PF_ON").getBoolean(null) && System.currentTimeMillis() < end) Thread.sleep(10);
            check(!c.getField("PF_ON").getBoolean(null), "the connection closed: the game's again");
        } finally {
            listener.close();
        }
    }

    /** Win.e as the game's hook writes it: the player's own presses of the named keys are counted. */
    private static void thePlayersOwnMovementKeysAreCounted() {
        Keys.GuardedKeys g = new Keys.GuardedKeys(new HashMap<Object, Object>());
        Integer east = Integer.valueOf('D');
        Integer west = Integer.valueOf('A');
        Integer other = Integer.valueOf('P');
        Long since = Long.valueOf(1L);
        Keys.watchPlayer(java.util.Arrays.asList("w", "a", "s", "d"));
        try {
            int before = Keys.playerMoves();
            ours(g, east, true);
            eq(Keys.playerMoves(), before, "our own press isn't counted");
            g.remove(east);             // the player taps the key we hold: its press never comes, the release does
            eq(Keys.playerMoves(), before + 1, "a tap of the very key we hold");
            ours(g, east, true);
            g.put(west, since);         // the other way
            eq(Keys.playerMoves(), before + 2, "a press against ours");
            g.remove(west);
            eq(Keys.playerMoves(), before + 2, "its release is the same press");
            ours(g, east, false);
            eq(Keys.playerMoves(), before + 2, "our release isn't counted");
            g.put(other, since);
            g.remove(other);
            eq(Keys.playerMoves(), before + 2, "another key isn't a movement");
            g.put(west, since);
            g.clear();                  // the game lets go of every key: that press is over
            ours(g, west, true);
            g.remove(west);
            eq(Keys.playerMoves(), before + 4, "a later tap of it counts again");
        } finally {
            Keys.watchPlayer(java.util.Collections.<String>emptyList());
        }
        int after = Keys.playerMoves();
        g.put(east, since);
        eq(Keys.playerMoves(), after, "nothing counted once no one asks");
    }

    private static void ours(Keys.GuardedKeys g, Object key, boolean down) {
        Keys.OURS.set(Boolean.TRUE);
        try {
            if (down) g.put(key, Long.valueOf(1L));
            else g.remove(key);
        } finally {
            Keys.OURS.remove();
        }
    }

    /** `gameready`: the window, the sign-in cursor (Win.g) past the opening and the menu (Win.h) built. */
    private static void aLoginWaitsForTheGamesSignInScreen(Map<String, String> contract) {
        java.util.List<String> menu = java.util.Arrays.asList("account", "password", "Log in");
        String starting = contract.get("ready_starting");
        for (int cursor : new int[] {999, 998, 997}) {
            eq(AutomaticLogin.readiness(new int[] {cursor, -1, -1, -1}, menu), starting, "still at " + cursor);
        }
        eq(AutomaticLogin.readiness(new int[] {2, -1, -1, -1}, menu), contract.get("ready"), "on the sign-in screen");
        eq(AutomaticLogin.readiness(new int[] {0, -1, -1, -1}, new java.util.ArrayList<String>()),
                contract.get("ready_no_menu"), "the menu cleared, about to be built again");
        String unreadable = AutomaticLogin.readiness(null, menu);
        check(unreadable.startsWith("{\"ok\":false"), "another build can't tell: " + unreadable);
        check(AutomaticLogin.readiness(new int[0], menu).startsWith("{\"ok\":false"), "nor an empty cursor");
        check(AutomaticLogin.readiness(new int[] {0}, "menu").startsWith("{\"ok\":false"), "nor an odd menu");
    }

    private static Map<String, String> contract(String path) throws Exception {
        Map<String, String> out = new HashMap<String, String>();
        for (String line : Files.readAllLines(new File(path).toPath(), Protocol.UTF8)) {
            line = line.trim();
            int eq = line.indexOf('=');
            if (line.isEmpty() || line.startsWith("#") || eq < 0) continue;
            out.put(line.substring(0, eq), line.substring(eq + 1));
        }
        return out;
    }

    private static void eq(Object got, Object want, String what) {
        boolean same = got instanceof Number && want instanceof Number
                ? ((Number) got).longValue() == ((Number) want).longValue()     // an int field against a long one
                : got == null ? want == null : got.equals(want);
        check(same, what + ": got " + got + ", want " + want);
    }

    private static void check(boolean ok, String what) {
        run++;
        if (!ok) {
            failed++;
            System.out.println("FAILED " + what);
        }
    }
}
