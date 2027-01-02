# What's new

## Unreleased

**Dungeons are still done once the day's farming is over** (untested in game)

- A farming spot or `farm` line on a dungeon spends no drop time, so neither the drop time nor the daily stopping time holds it. This covers the experience caves and the dungeons Uncle Farmer is sure of.
- A run with dungeons as well as public farming (a `dungeon` line or step, a farm on a dungeon) is no longer refused or ended for the drop time or the daily stopping time: it says once that the public farming is skipped, skips it, and does the dungeons. The same when the limit comes in the middle of a farm: the character leaves the monsters and the run goes on.
- **Autopilot:** the dungeon steps of **After farming** are no longer left out of the script of the day (**Write the script of the day now** puts them in a script written before).
- A share of the day's drop time set on a plan's dungeon spot takes nothing from the other spots' time.
- The secret room spends drop time, so its visits are still held: a farm on a dungeon makes no share trip and no practice there past the limit.
- Dungeons that take a run past the reset end its day: a character chain then starts only its gathering rows, and a run carried on farms no public map.
- A stop that leaves the character to you (come, home, low HP) runs `on_stop` without its dungeons.

**One experience card, not two**

- After a script's `use` of an experience card, a farm with experience cards ticked no longer uses a second one when the character sheet hasn't shown the first yet.

**Save on fares** (untested in game)

- A new box in **Advanced, Travel**, off by default: **Pay a fare only when it saves a long walk**. A ride of 1,000 arnebia then counts as 600 more steps, so the bot walks when the ride would save little; it still pays when there is no other way. A teleport stone, which is used up, then counts as 3,000 steps; the hearthstone counts nothing.

**Remember exits that lead elsewhere** (untested in game)

- A new box in **Advanced, Travel**, off by default: **Remember exits that took me elsewhere**. An exit that twice in a trip led to another map is written down and left out of later trips for 14 days, unless there is no other way; it is forgotten as soon as it works again.

**A script can restart its game** (untested in game)

- A new command, `restart_game`: the game closes, is opened again and logged in to, and the script starts over from its first line; 3 times a game day for a character by default (`max=` allows 1 to 5). It is refused, with the reason, in a dungeon, under attack, in `on_stop`, a Before or After farming step, a chain or a transfer. Stop on that game, or Stop every bot, while the game is closing keeps it closed.

**Favorite plans and scripts** (untested in game)

- In the Plans list's menu, **Set as favorite 1, 2, 3**; **Run, Start favorite** then starts it on the selected game, with a key of your own from File, Keyboard shortcuts if you like.

**A game without the agent is said at Start**

- When Start finds no game while a Mist World runs without the agent, Uncle Farmer says so and what to do: close and reopen the game, install the agent, or wait while the game starts.

**Skip one scheduled time** (untested in game)

- In **Run, Schedules**, a schedule waiting for its game has a button and a menu entry **Skip this time**: only that time is skipped, and the next ones run as before.

**Several games at the login screen** (untested in game)

- A new box in **Run, Schedules**, off by default: **Several games at the login screen: use Uncle Farmer's own**. A schedule, a run carried on or a waiting script then takes a game Uncle Farmer opened, or opens one, and never one you opened.

**More for scripts** (untested in game)

- A new value, `xp_left`: the experience the next level still needs (-1 when it isn't known or at the top level), e.g. `stop_when xp_left >= 0 and xp_left < 100000`. A script that already uses that name for its own value keeps it.
- `key page2+j` (also with `shift`, `alt` or `lctrl`) uses the skill on that key of the second skill page, and leaves the page that was up as it was.
- A new command, `wait_text "text"`: the script waits for a line of the game holding that text (30 seconds unless `timeout=` says otherwise) and gets it in `text_line`. The answer to a `talk`, `choose`, `use`, `key`, `hold` or `chat` just before it counts too. `from=chat` listens to the players' chat lines instead, and `from=all` to both, so another player can then set the script going; private messages are never read.
- In the script editor, **Ctrl+F** (the **Find** button) looks for a text, **F3** goes to the next place and **Shift+F3** to the one before; the line found is said.
- A new command, `read_menu "text"`: it reads the line of the open menu holding that text without choosing it, and gives `line_found`, `line_text` and `line_number` (its first number, or the one in a pattern's group).
- New values `card_bonus`, `card_paused` and `card_seconds` (the experience card), and a new command, `read_item <name>`, which reads the description of a worn piece into `item_text` (`item_found` says whether you wear it).
- New values `my_name`, `my_class` (the class in English), `in_gang` and `gang_id`, so one script can serve several characters.

**The game's voice without cutting off NVDA** (untested in game)

- A new box, **The game speaks without cutting off NVDA** (File, Settings, Speech and language; off by default): the game's own lines no longer stop what NVDA is reading. Restart the game once for the new agent (94).

**Reply to the last private message, and read or copy a chat line** (untested in game)

- A new command, **Messages, Reply to the last private message** (Ctrl+Shift+Y, also in the Chat window): the chat of the game that received it opens on its sender, ready to type; what was already typed stays.
- In the Chat window, a line's menu has **Read in a text box** and **Copy** (Ctrl+C).

**Alerts when you aren't watching** (untested in game)

- A new **Alerts** page in File, Settings, all off by default. **Remind me that a run is paused** plays a sound and says so every few minutes while you leave a run paused. **Play an alarm sound** and **Show a Windows notification** tell of a run that ends on an error, a lost game or a stop nobody asked for, and of a scheduled run missed, skipped or not started.

**A player attacking you is said** (untested in game)

- New boxes under **Players who attack me** (Character settings, Fighting; off by default): **Say when a player attacks me** names a player, or the owner of a pet, whose casts hit or are dodged, once a minute each. **Go to town with the hearthstone when a player attacks me** leaves the farming map then, as for a lost fight. These departures and the flees for low HP are counted together: the third of either within 30 minutes ends the run, and the reason it gives is that of the last one.

**A lost internet connection is said as such**

- While waiting for a server that doesn't answer, the bot asks Windows whether the computer has internet, and says "the internet connection is down" instead, and when it is back. Nothing is sent anywhere, and the waits and tries are the same.

**Why each run stopped, in the Results**

- The report of a run now has a line **Stopped:** with the reason, as it was said when the run ended. It is kept with the results, so the Results window shows it for past runs too; several runs added up have none.

**A second try at a corpse an attack cut off** (untested in game)

- A new box, **One extra try at a corpse an attack cut off** (Character settings, Fighting; off by default): a walk to a corpse or a harvest cut by an attack is taken up once more after the fight, while the corpse is fresh.

**A chest next to you, even when attacked** (untested in game)

- A new box, **Open a chest next to me even when attacked** (Advanced settings, Fighting; off by default), with the HP percent it needs (70): a chest within 4 steps is opened while monsters hit you, with no boss near, once; then the fight. HP falling under the mark on the way drops it. Potions and heals go on while the chest is waited for, and under attack its menu is asked once.

**Your highest pet with none ticked** (untested in game)

- A new box, **With no pet ticked, take out my highest pet** (Character settings, Travel and pets; off by default): the pet list gives no level, so each pet's description is read once between fights, and the highest one ready comes out. With it ticked, the supplies the bag manager offers include the pet's potions and food.

**The Mage's own way of fighting** (its sounds, ranges and timings measured in game; not yet played by the bot)

- The Mage has a profile of its own, as the Elf and the other studied classes do.
- **Ice Arrow** no longer takes the place of every Magic Sphere: it opens on an untouched monster far off (Ice Lance follows), else goes just before an Ice Lance is ready, never without Ice Lance on a skill key, and at five Ice Spikes only with Ice Finger. The bot counts the spikes (an Ice Lance uses them up) and reads them with the accumulation-points key once enough arrows have hit to build five.
- The bot no longer takes every Ice Lance for a freeze, which could start an Ice Arrow into a monster's swing.
- **Frost Nova** now does freeze the monsters striking you to protect an Ice Arrow that would follow it, even when your target stands farther off, and not against a boss, nor while your Blizzard or Aqua Jet would break the freeze.
- A blow that lands while an **Ice Arrow** is being cast, with no shield, stops the bot pressing it again; once the blow has taken HP, the next skill goes at once.
- **Ice Shield** goes up at the first strike of a monster (not as a fight starts), again whenever it is ready while you are struck, and when walking off from a boss. While a monster strikes you, Ice Arrow is used only under a shield no HP was lost through. **Winter Horn** is used in every fight (in a dungeon, for a hard one), and named when it is on no key.
- **Ice Barrier** now has its 30-second cooldown, as its text says: once cast, the bot no longer presses it again while the game refuses it.
- Cold Winter, Ice Barrier, Ice Shield, Retract the Barrier and Blizzard are now confirmed by the sound the game plays, as it sends no report of them. With an older agent, Ice Shield, Ice Barrier, Cold Winter and Blizzard are pressed once and left to their cooldown.
- **Blizzard** is cast on targets up to 16 steps away, not 10.
- A channel that a talent makes faster no longer makes the bot press too early, and no other skill is pressed while Ice Arrow is channelled, unless a blow has broken it.

**The field log records presses that came to nothing**

- The field log now has a line when a skill pressed again and again was not cast (cut by a hit, refused, target lost), when a skill's page would not turn, and for each dispel, and each free cast pressed that way in a fight, whether it went, to find out from a log what went wrong. A skill pressed once (**Press a skill again and again** unticked) has no such line.

**A dispel that never goes out is said** (untested in game)

- The bot took a dispel that never went out for a debuff that dispels can't remove, and left it. It now learns that only from a dispel the game reports cast; after three that never went (a wrong key, say), it says so once and leaves those debuffs until their number changes. No dispel is pressed while your MP can't pay for it.

**An Elf without Blazing Combo can channel** (untested in game)

- A new box, **Channel Pyroblast and Blazing Storm without Blazing Combo (Elf)** (Advanced settings, Fighting; off by default): without that talent, the bot casts them through their casting time, when no blow would break it: Blazing Storm on two monsters or more, Pyroblast otherwise.

**Suppress and Vengeance after a dodge** (untested in game)

- A new box, **Use Suppress and Vengeance right after a dodge** (Advanced settings, Fighting; off by default): the bot uses the Warrior's Suppress on a monster that has just dodged your attack, and the Orc's Vengeance just after you dodge one.

**A skill broken by a hit is not pressed again** (untested in game)

- A hit breaks a skill that takes time to cast (Divine Fire, Sear, Ice Arrow...), unless a shield holds. The bot went on pressing it, each press starting a cast the next hit broke, and could end up saying the game would not let it hit the monster. It now stops at the blow, counts no refusal and goes on; an Elf's Magic Shield, once heard, keeps the cast going. Heals are still pressed again.
- Walking off from where a skill was being cast no longer waits for it.

**Skills of page 2 without turning the page** (untested in game)

- With the game restarted since this version, a skill on the second skill page is pressed without turning to page 2 and back, so less time passes between two skills.
- The page is still turned for a dispel (a cast on yourself with Shift), to put a skill on a key, and when page 2 is up and the next skill is on page 1. With **Press skills through the game, not the keyboard** unticked, it turns the page as before.

**Logging in right after the game starts** (untested in game)

- A schedule, a script, the character chain or a run being carried on no longer fails with "no game window" or "server selector is unavailable" when the game has only just started: with the game restarted since this version, it waits until the sign-in screen is there (two minutes at most), then logs in.

**A walk that gets stuck says so** (untested in game)

- **walk**, **go** and **travel** in a script, **Walk to**, a message's **home** and the way back at the end of a run no longer say you have arrived when the walk got stuck: they say which spot they couldn't reach and where you are. A script goes on with its next line, and whoever sent `home` to a farm hears it too.
- Walking up to an NPC says "arrived" only when you are next to it, `come` answers that it is stuck instead of "Here, next to you", and an NPC whose places couldn't all be reached is no longer said not to be there.

**Abandoned factory's conveyor belts** (untested in game)

- The bot can now reach the whole factory. The walls that let you through one way only are read from the game's own map, so it takes each opening the way it goes and no longer pushes against a closed side. Turkey cave is read the same way and walks as before.

**Waiting, Stop and the character chain** (untested in game)

- During a `wait`, your character stays logged out while its game window is used (you play another character there, or another account is on) instead of failing five logins and stopping the run. During a run's wait, the window is then yours as in a pause: the game speaks, and your Shift, Ctrl and Alt work.
- A `wait` with no run going can now be ended with **Stop** or **Stop every bot**. A **Stop** that comes during the login says that the character may still come in.
- Character chain: a character whose game was lost now carries on at its new try from where it was, so what it had bought or sold is not done again. A chain you stop first forgets that place.
- Character chain: when a lost game is not opened again, the chain goes on in another game instead of stopping.

**Spanish, Turkish and Brazilian Portuguese are complete**

- The lines that still showed in English in these three languages are now translated: about 1,300 in Spanish and in Turkish, and 600 in Brazilian Portuguese. No native speaker has read them yet.

**Some classes use their skills while walking off from a boss** (untested in game)

- Only while the bot walks away from a boss, each skill only when it is on a key and ready, never one set to **Never**.
- **Elf**: Magic Shield at once. Once about 20 steps away, she stops, drinks a potion if she needs one, casts Invisibility and does nothing until it ends, so that the boss loses her. She moves on early only if the boss comes close or casts at her.
- **Priest**: Concentrated Will at once; Divine Protection when something holds her where she stands.
- **Sorceress**: Undying Resolve at once.
- **Hunter**: selects the boss and jumps back from it with Escape once it is within 20 tiles (the game sends no skill farther), never over a wall, a door, a ledge, a danger zone or a no-go circle, nor towards another boss.
- **Assassin**: Shadow Steps at once; Shadow Cloak once the boss strikes or a debuff lands.
- Invisibility, Escape, Divine Protection or Shadow Steps learned but on no skill key: the bot now says so once.
- The Mage, the Warrior and the Orc use nothing.

**Dispels, area attacks and talents** (untested in game)

- A **Priest** now also removes debuffs with Group Dispel, when Holy Light is cooling down or is on no key.
- An **Elf** with Blazing Combo now takes Blazing Storm when it would hit two monsters or more in its arc, and Pyroblast otherwise, in a pack too when Blazing Storm is on no key.
- A **Warrior** left on Auto keeps Whirlwind Slash for two monsters or more, or for a long fight.
- **Severe Wound**: Rupture after a critical Cleave, while the monster still has at least three times as much HP as that Cleave took from it. **Cleave Combo**: Sweep Attack waits for Cleave.
- **Spiritual Concentration**: after a critical hit the Sorceress casts her biggest attack (not a damage over time, which lasts far longer than those seconds).

**Potions and toolboxes** (untested in game)

- A time between potions you type that is shorter than the potion's own cooldown is no longer used: the bot waits the potion's own, for your potions as for the pet's.
- A toolbox on a key no longer goes off in the middle of a fight for a piece that is only about to break: the bot waits for the end of the fight, 30 seconds at most. A broken piece is still repaired at once.
- A piece that warns again soon after its repair, three repairs in a row, gets no more toolboxes: the bot says so with its name, and takes it to the blacksmith where your settings allow. Ten minutes of fighting without a warning, a repair at the blacksmith or the piece breaking ends that.

**A silent game, sleep, zip files and blocked updates** (untested in game)

- A computer that stalls for a moment no longer closes a healthy game: when the link to a game goes silent, Uncle Farmer says so and tries a new one first, and carries on in that game without using one of the day's three restarts. **Stop** on that game cancels it, and a run you start there takes the game over.
- The computer no longer goes to sleep by itself while the bot works or a schedule waits (the screen can still turn off). A box on Settings, Farming day turns this off.
- Started from a temporary folder, Uncle Farmer now says so and closes, and says to copy your settings, profiles, plans and scripts into the new folder. Started from a folder it can't write in, it says so and goes on. Opened straight from inside a zip in Windows Explorer, Windows still shows its own error first: extract the whole zip.
- An update blocked by Windows security (an antivirus or Smart App Control) is now said plainly, with the fact that your version still works.

**Chat** (untested in game)

- In the Chat window, **Enter** on a written line, or **Private message to this player** in its menu (**Shift+F10**), opens your private conversation with that player, ready to type into. **Enter** on a voice message still plays it.
- One player no longer gets two automatic replies within 20 seconds, and the count of replies starts over only after the quiet time that follows the goodbye, so two bots can't answer each other all night.
- With more than one game, each chat line read aloud starts with the character's name.
- A voice message goes where it was going when you started recording, whatever you look at meanwhile.

**Attack while moving now does its job**

- The box **Attack while moving** (Character, Settings, Fighting) now does what its name says.

**The game's follow key can walk with your movement keys**

- Tick **Follow key walks with the movement keys** (Character, Settings, Fighting; unticked by default). While Uncle Farmer is open and no bot runs in that game, one press of the follow key then walks your character to the selected target and two presses follow it, round walls, NPCs and other players. A movement key stops it, and it waits while you hold Shift, Ctrl or Alt.

**Keep your distance from a boss you fight** (untested in game)

- New on the **Bosses** tab: **Keep my distance while fighting a boss** (unticked), with the steps to keep (19, from 5 to 30). It is for a character that fights from afar, in a fight with a dungeon boss, or with a field boss when **Keep away from bosses** is unticked.
- When the boss comes more than 2 steps closer than that, the bot moves round it to a spot at that distance from which it can still shoot it, without walking past it, and fights on from there. It stays out of your no-go circles, the demonized elites you leave alone, danger zones and doors, and inside the farming area. Potions, heals and shields go on during the move, even through a stun; a heal of your pet or of a teammate makes it stop the time to cast it. A boss that keeps catching up is fought where you stand for a while.
- A boss that catches up three moves in a row is fought where you stand, and your class's shield now goes up at that moment (Magic Shield or Lava Armor, Concentrated Will, Undying Resolve or Summon Spirit, Ice Shield). A Hunter's Turtle Guardian stops attacks, so it isn't raised.
- It works while following a player too, for a healer only as well: the bot no longer walks up to the player standing beside a boss, stays within its heals' reach of them, and of the team, where it can, and walks round the boss. A `come` still walks right up.
- With that box ticked on a character that fights from close by, the bot says once at the start of a run that it changes nothing for it.

**One account on two servers, waiting and login scripts** (untested in game)

- Two characters of one account on two different servers can be in together. The bot now compares the account and the server, so a character on the other server no longer makes a schedule wait, drops a login script or ends a run.
- The character chain, the arnebia transfer and a run carried on now wait, as a schedule does, while the account is in use on that server, up to 15 minutes. The chain then puts that character at its end for one more try, the transfer stops and keeps its place, and the carried-on run keeps its place too: Uncle Farmer offers it again at its next start, the same day of the game. If the chain's game was lost as well, the chain opens another for its next character.
- After a `wait` by private message, the bot logs your character back in only once no other character of its account is on that server, this game included. It says who has the account, and **Stop** ends the wait.
- The arnebia transfer now refuses to run between a character of S1 and one of S2, and says why: the Soul Storehouse is not shared between the two servers.
- A scheduled start whose server doesn't answer waits for it, up to 6 hours and not past the day's stop. **Stop** cancels it. The history says how long it waited.
- A script that starts with `login`, started by hand, asks **Yes or No** before it puts another character of the account out of the game.
- **F5** and **Start** now run such a script with no game open, or while the selected game's bot runs.

**A healer without blue potions stops with its red ones** (untested in game)

- A Priest or a Sorceress that drinks no blue potions (**Use MP potions** unticked, or none to drink and no restock rule able to bring some) now stops when its red potions run out, and says why, instead of going on with the heal skill alone until the magic is gone. With blue potions it goes on as before, and **Stop when the potions run out** unticked still never stops.

**Walking off from a boss goes round it** (untested in game)

- Walking off from a boss or a demonized elite, the bot goes round it instead of past it: it picks a spot on its side of the boss first, one it can reach without coming closer to it, and walks past it only by a wide way round, or when there is no other way.
- Leaving a map because of a boss, the walk to the door goes round the boss too.

**Schedules and login scripts** (untested in game)

- A schedule no longer puts another of your characters out of the game. When the character's account is already used in another game, it waits and says who has it, as for a busy game.
- A scheduled run whose login fails is tried again 1, 3 and 5 minutes later, unless no other try can work (a refused password, no saved account) or the next one would come after the day's stop. **Stop** cancels it. If it never gets in, the history says **error** and why, not **stopped**.
- A script that starts with `login`, started by hand, now runs in that character's game, or logs the character in, instead of running on whoever is in the selected game. When a game has to be opened, the script starts by itself once it is there. If that window is closed, taken by another character or not ready after 5 minutes, or if another character of the account comes into a game meanwhile, the script isn't started and the bot says why.
- The **Pause** key pressed again where you pressed it stops such a script, even when it runs in another game, or cancels the wait.

**A door that leads somewhere else no longer makes a trip go to and fro** (untested in game)

- An exit that took the character to another map than planned could be taken again and again, until the trip stopped with "didn't arrive". When it happens twice in one trip, the trip now goes on without that exit, and says which exit it was and where it led. With no other way, it stops and says so. A move by your own hand in a pause, or by the hearthstone, doesn't count.

**Automatic answers are no longer taken for commands** (untested in game)

- With two of your characters trusting each other, an answer of one could be obeyed by the other: "Home." sent the first one home too, and in Turkish and Urdu "Send buff, or buff off." was answered back and forth without end. Those answers and a few help texts are worded anew.
- An answer that would still read as a command, because of a name or a plan it quotes, or a reply line of your own, is sent behind a dash. What you type in the Chat window is sent as written.

**Skills: shared cooldowns, keys moved in a pause, no magic left** (untested in game)

- An Orc with **Ignore the Pain** and **Furious Recovery** on its keys no longer presses one while the cooldown they share still runs: both wait 60 seconds, whichever was used.
- After a pause, the skill keys and talents are read again: move a skill or change a talent, go on, and the bot presses the right keys. Cooldowns under way are kept.
- A Priest or a Sorceress without enough MP for the heal skill drinks red potions at the usual mark again, instead of waiting for half HP, with **Use MP potions** unticked too.
- While there isn't the MP for the heal skill, it is no longer pressed, on your character, the pet or a teammate, and the pet's potion isn't held back for it. It is used again as soon as the magic is back.
- The bigger heals (Light of Miracles, the healing totems and the like) wait in the same way, each for its own magic cost. While Soul of Redemption runs, heals cost no magic and are not held back.

**The Equipment Enhancer does every identical piece** (untested in game)

- With two or more pieces of one name in your bag, the same in quality and level, it brought only one to your goal and went on to the next name. It now does the others too, one after the other, and says so. **This spends more than before** if you keep a spare copy of a piece you ticked: put the spare in the storehouse to keep it as it is.
- A run stopped before your goal (**Stop**, something running out, or a piece given up after its failures) is gone on with by the next one: it takes exactly the pieces it had taken up, the most advanced first, even though their levels now differ. Another piece of that name, such as a spare at a lower level, is left alone until they have all reached the goal, or you change the goal or untick the name. Pieces at different levels that no run took up are left alone, as before.

**The script editor finds the line in error in Turkish** (untested in game)

- **Check (F5)** now puts the cursor on the line in error there too.

**The Elf's free Pyroblast and Blazing Storm are no longer lost** (untested in game)

- After two critical hits, the free cast was often refused by the server and then forgotten: it was pressed once, a moment before the global cooldown ended. It is now pressed until the game casts it, as the other skills are, within the skill's range, and never long enough to cast a second one. If the game still casts nothing (a stun, the monster gone first), the free cast is kept and tried again a moment later.
- A free Pyroblast or Blazing Storm is no longer pressed at a monster farther than the skill's 20 yards: the game sends nothing there.
- Skills pressed once (heals, dispels and buffs between fights, heals of a pet or a teammate) are no longer pressed before the global cooldown ends either: they wait for its end.

**Trips go round Polson Wetland when the character can't cross it** (untested in game)

- From **Giant rock City** to **Underwater World**, Crystal Palace or Marion Sea, and back, the shortest way is an airship and then Polson Wetland. A character with no Poison Immunity and no fusion beast spent the fare and then stopped at the wetland's door. It now walks round it instead.
- When a beast is refused at the door, the trip goes round too. With no other way, it stops and says why, as before. With Poison Immunity or a fusion beast, nothing changes.

**Boss zones are farmed while no boss is around** (untested in game)

- The zone of a farming map where its boss may appear was never farmed, boss or no boss: a quarter of **blood red castle**, across its middle, and nearly the whole of **mysterious tomb** (5223), **abandoned factory** (5203) or **Flame Cave** (5243), where the bot only fought what attacked it. It is now farmed like the rest of the map. The bot keeps out of it from the moment a boss is seen until the game says it is dead, or it hasn't been seen for 5 minutes on that map. Keeping away from the boss itself is unchanged.
- **This takes more risks than before:** a boss can appear right beside your character in its zone. To never farm these zones, as before, tick **Always stay away from boss zones** in the plan's farming spot, on the Monsters tab, or write `bosses=avoid` on a script's `farm` line.
- Dungeons and other special maps always keep out of their boss zones, as before. So do the zones a boss shares with elites, when the plan stays away from elite zones.
- A patrol loop and your own patrol points pass over the points in a zone the farm keeps out of, and the walk to another part of the map after minutes without a kill stops for a boss.

**Chat messages about bosses** (untested in game)

- A boss that dies and comes back is told to the chat rooms you ticked again. Before, one message was sent for the whole run: the new boss often has the same number in the game as the one before. It is told again when the game said meanwhile that it was dead, or after 30 minutes without seeing it, and never more than once every 10 minutes on a map, as before.

**The Before farming list, next to the farm** (untested in game)

- **Skip this list when the run starts on its first farming map** now also covers a farming map one door away from it: a run started on the way to its farm goes on, instead of a trip to town and back first. In a town the list still runs, beside the farm, and now on the farm's own map too. The box's label is shorter.
- A run cut off in the middle of that list finishes it when it is carried on, wherever the character is.

**Signed updates** (untested in the app)

- **On the Dev release channel, an update that isn't signed, or whose files aren't the signed ones, is now refused.** The message says why, your version still works, and you can try again later. The Dev builds since 1.2.5-dev.735 only warned about it and installed the build all the same. An expired signature never stops an update.
- Stable releases are checked the same way from this version on: it takes signed stable updates only. The versions before it update to it as before.
- The signature is checked before a bot is stopped or a game is closed. When its files don't come, they are asked for three times. An update your copy would refuse isn't offered at start; **Help, Check for updates** says why. A check that passed is written to `logs/updater/updater.log`.
- You can always update by hand instead: unpack the new release over the Uncle Farmer folder.
- The `update_signature` line of `settings.json` does nothing any more: no setting changes what is checked.
- For whoever releases: CI's run on `dev` publishes a build only once it is signed, and checked as a player's copy would check it. When anything is wrong the run fails, nothing is published, and the previous build stays. The run on `master` does the same and makes a draft that a person publishes. `release.py` only builds locally now. The steps of a release have changed: the version changes on a release branch, and `master` goes back into `dev` after each release (`CONTRIBUTING.md`, "Releasing"). `docs/UPDATER_SIGNING.md` says how a build is signed by hand and how a key is replaced.

**Teleport skills among monsters, the hearthstone box, results after farming** (untested in game)

- **A Mage or an Elf raises its shield before teleporting among monsters**: **Ice Shield** for a Mage, **Magic Shield** for an Elf. While the shield holds, a hit doesn't break the 10-second cast. Magic Shield lasts no longer than the cast, so the end of an Elf's cast is not covered. A shield on no key is cast from the combat skills panel. With no shield to cast, or the cast broken off all the same, the bot doesn't teleport from there: it goes all the way without the skill, or first to a map without monsters and teleports from there, whichever is shorter. Shops, the storehouse, the blacksmith and the other errands are chosen the same way. Where there are no monsters, it teleports at once, as before. When nothing but the skill gets there, it casts it anyway.
- With no shield to cast among monsters, the bot now gives the skill up before walking out of town to cast it. Behind a shield, it checks the skills panel's cursor again right before the key. An errand chosen without the skill goes round Polson Wetland too, and a shield on no key is said to be cast only before a teleport.
- **To end on a map without monsters, go home with the hearthstone first** (Character, Travel and pets) is now **off** by default, and is **unticked once in your saved settings** too: tick it again if you want it. The other hearthstone choices are unchanged.
- The farm's results now count, among its shards **sold** and **stored**, what the After farming list then sells or stores of what that farm picked up, and what a script sells or stores in its `on_stop` block, where the Autopilot's script of the day has those steps.
- French, Spanish, Brazilian Portuguese and Urdu: the end choice **Where it is** now reads "stay where you are", not a question of location.

**Check only saves nothing, the blacksmith keeps your reserve** (untested in game)

- **Check only** in the Tools windows no longer saves what the window shows. It checks with it, says "Check only: nothing was saved or bought.", and the window shows it again until Uncle Farmer is closed, so **Save** or **Start** can keep it. Cancel drops it.
- **The blacksmith now respects *Never spend arnebia below***, as the potions do: under the reserve and the fee it makes no trip, and a broken piece then stops the run (with **Stop if broken gear can't be repaired** ticked), saying why. **This stops more runs than before:** with the reserve at 20,000 as it is unless you changed it, a character with less than 21,000 arnebia is no longer repaired there.
- Turret firing: the settings are greyed while **Fire each turret once a game day** is unticked. Their values are kept.

**Daily chores at the start of a run, and tools that stay put** (untested in game)

- At the start of plans and scripts, a chore that can't finish is tried 3 times a game day at most, one try a start at most, then left until the next day. **Tools, Daily chores** always tries it.
- A plan or script refused at its start (the stop time, the drop time, the next level) still does the day's chores it would do there, without practising in the secret room, and not going into it at all when the next level is near or the start is refused for the drop time you save.
- A daily stop time that comes during chores lets them finish (30 minutes at most), then the run stops without farming. Practising in the secret room still ends at the stop time itself.
- A Daily chores step set to **Must succeed** now fails when something went wrong with a chore, and not when there was nothing to do. Before, it never failed.
- A script line `chores only=` with no chore name is refused. Before, it did every chore.
- **A Tools job that didn't move your character no longer takes it away** when it ends where it started: **Clean the bag now** among monsters used to end with a Hearthstone or a walk to a safe map.

**Daily chores: your choices for pets, construction and the donation** (untested in game)

- Pet rebirths, Contribution Chests and construction builds each have one list: **None**, **1 a day** or **2 a day**. What you saved before is shown as it was, and what belongs to a chore set to None is greyed.
- Pet rebirth: **Stop when the pet's assets reach** (empty by default) makes no rebirth once the pet has that many assets, or when they can't be read. A rebirth can lower them, and the window now says so.
- **This rebirths less than before.** A pet picked in the list is taken; when more than one of your pets answers what you typed, or two are listed alike, none is rebirthed: name the pet in the game or type its full name. Before, the bot took one of them.
- **The gang donation now comes after construction and the Animal Shed**, so what they pay counts for it.
- Construction: a new **Build first** list, damaged highlands (as before) or posts and camps.

**Turret firing: who to spare in our gang's area** (untested in game)

- A new list on the Turret firing page, **Who to spare**, with four choices: everyone close to me, trusted players and my other characters, friends in the game and my other characters, or only the names below (what the bot did before). The names you typed are spared with every choice.
- **This spares more players than before.** The choice unless you change it, for profiles saved before too, is **Everyone close to me**: your other characters, your team, your trusted players and your friends in the game are no longer shot. Choose **Only the names below** to shoot as before.
- When a list your choice needs can't be read, nothing is fired, the bot says why, and it doesn't count as one of the turret's tries (at the start of plans and scripts it is still one of the 3 tries a day of the turret firing chore).
- Each player hit is said at once, not only in the summary at the end.

**Daily chores: only what the game confirms is written down** (untested in game)

- A second menu that doesn't come (the bank's Value Product list, the donation amounts, the Pet Trainer's pets and pet page, Guard Captain Suke's question) is asked for again, 3 asks in all. Before, it was often written down as done for the day with nothing done.
- A construction place that doesn't answer or refuses keeps construction due, with the game's reason, instead of "no place took more today".
- Contribution Chests, pet rebirths and builds are counted as they are made: a run cut short never makes more than you set, a confirmed chest exchange counts even when the chest is slow, and raising a number later the same day lets the next run make the rest. A confirmed exchange that brought no chest and spent no contribution (a refusal in other words, such as a bag too heavy) isn't counted, and stays due.
- A chore that runs past 00:00 GMT is no longer written down for the new day.
- A death during "the day's chores first" no longer ends the run as an unexpected error: the chores go on, and after three deaths the run goes on without them. A game lost during them no longer makes the Before farming list run again, and a server restart due within minutes is waited for first.
- A list of done chores that can't be saved is said, and is no longer taken for a lost game.
- Check only says when a chore is already done today.
- The Daily chores window: Alt letters for Save and the daily numbers, the arnebia reserve presented as shared by every tool (beside the donation), and the pet, chest and construction settings greyed while their chore is off. The box on the **When** page says what it does: the day's chores not done yet, at the start of every plan or script run.
- "No daily chores to do" and "the day's chores first" are spoken.

**Daily chores: gang donation, construction and Animal Shed** (untested in game)

- A donation is written down only when the game thanks you, when the arnebia has left the bag, or when it says you have already donated today. Before, a diamond donation was always announced done, and a list without your amount was taken for "already donated". A confirmation that doesn't come is asked for again, 3 asks in all.
- A feed is written down only when its arnebia arrives or the game says you have fed today; otherwise the Animal Shed is asked again, 3 asks in all, and the feed stays due. An unrelated line said by the game no longer turns a feed whose arnebia came in into "not fed".
- A construction place that pays no arnebia (your rank) counts only once the game says you built there today. A place that offers nothing to build leaves construction due.
- A highland that won't let you in no longer stops the repairs of the others.
- Stop inside a highland says the character is still there; a later run leaves by the highland's Teleportation circle.
- Check only says when the arnebia reserve would stop a donation, and names a construction place not yet used today.
- Clearer words: "builds made: 1" instead of "built 1 times", and the arnebia a build pays depends on your rank.

**Daily chores: bank income and pet rebirth** (untested in game)

- Every Value Product card's income is collected. Before, only the first card was ever chosen.
- The bot says what reached the bag from the deposit and the cards, and writes the bank down as done only when the game answered each of them. Before, "collected the deposit income" was said and the day written off whatever happened. If nothing arrives and the game says nothing, the bank stays due.
- A rebirth counts only when the pet's page then shows one fewer free rebirth, so a refused one is no longer counted. One pressed and cut short, by Stop, a death or a lost game, counts in your number, so a later run doesn't re-roll once more than you asked.
- A pet page or a list of pets that doesn't come is no longer "no free rebirth left today" or "no pet called".
- A pet is matched by its full name first, then the given name, then the kind. An unnamed pet whose kind the character scan shortens (**Eagle** for **Wild Eagle**) is found, and is no longer listed twice in the window.
- A failed last visit to the Pet Trainer keeps the count and says the new assets were not read.

**Daily chores: turret firing** (untested in game)

- A turret that didn't fire is no longer announced as "every turret has fired today": the result says what happened to each listed turret. Saving a change to the firing settings makes the ones that didn't fire due again: the next chores run tries them. Check only looks at them too, without firing.
- A turret menu that doesn't come is asked for 3 times in all before it counts as one of the day's three tries, and one chores run counts one try at most for each turret, also when construction visits it first. The result says how many tries are used, and that nothing tries again until another chores run starts.
- The When page lists each listed turret, also one not tried yet, instead of the day's old result after you change the settings.
- A turret with nothing to hit says why (a gang or number not found, at or below the limit, taken by another gang). A number that isn't in the gang's list is no longer called a change of owner.
- A turret whose targets are all paired with another turret, with no fallback highland, is no longer visited, and the window says so.
- A "come" or "home" obeyed inside a highland no longer ends with "couldn't get back from the highland" and the chores going on.
- A failed way out of a highland no longer hides the shot or stops the other turrets.
- With "fire even when occupied", the shot is made on construction's visit, as meant. Our own gang's highlands are read again on each chores run.
- A slow next page of a gang's highlands is no longer read as the end of the list, and a list of areas that doesn't come is no longer "our gang may not have that area".
- A highland added again with "fire even when occupied" ticked says how to turn it on for the one listed, and the When page lists each turret once.
- "Random gangs" are now called fallback highlands: they are tried in order, when no target can be hit.
- Turret firing is translated into Urdu, Spanish, Portuguese and Turkish.

**Gear repair: the blacksmith when no toolbox can** (untested in game)

- **Repair gear** (Character → Settings → Fighting) is now a choice: toolboxes from the bag, else the blacksmith (the new default); toolboxes from the bag only (as before); or no repair. A profile with the old box ticked takes the new default once; an unticked one stays at no repair.
- With the new default, when gear is about to break or breaks and no toolbox can repair it, the bot finishes its fight, goes to the nearest city blacksmith, repairs just the warned and broken pieces (1,000 Arnebia each, never diamonds) and goes back to what it was doing. It also goes at the end of a run, before the end place, for what is still to repair. From a dungeon, a wedding hall, a secret room or a gang's area it waits until it is out.
- A toolbox's level limit is now checked against each damaged piece's own level, read from its details (your screen reader may read them), instead of your character's level. A toolbox that reaches none of the damaged pieces is not used (no Small Toolbox spent on level 70 gear), one that covers a low piece is used even on a high-level character, and the pieces above its limit go to the blacksmith.
- While following a player, a broken piece that no toolbox can repair now sends the bot to the blacksmith instead of stopping (with the box below ticked); it then goes back and looks for the player again.
- **Stop if broken gear can't be repaired** now comes only when no toolbox, and with the new default no blacksmith either, can mend it, and it ends the run, including from a trip to the bag, a chore or a tool: before, the bot said it was stopping and went on. A Before farming list and the chores still to do end with it. When it comes while farming, the **After farming** list still runs, as after any farming that ends by itself; a step of that list that runs into the same stop ends the list there. The box is greyed when **No repair** is chosen.
- The toolbox used is the cheapest one that covers the damaged pieces, on a hotkey or only in the bag: before, a dearer one on a hotkey was used first.
- The blacksmith is only confirmed when his list asks 1,000 Arnebia or less for the piece. A death on the way to him counts as one of the failed tries, so the same way isn't walked again at once.
- A death or a lost fight on the way to safety no longer loses the stop for broken gear: before, the bot went back to farming with it.

**Secret room: practising there is watched over** (untested in game)

- While the bot practises or waits in the secret room, a full bag is thrown away and stored at the room's own storehouse, by the lists of Bag and supplies. Nothing is ever sold there. If it is still full while practising, **When the bag is full** applies: stop the practice, go to town and come back, or keep practising.
- Corpses are harvested there when harvesting is on: every fresh one, including those left by other players' assistants.
- "home", "come" and the other private message commands are obeyed within seconds, no longer after the visit.
- Nothing is fought in the room, where the character cannot attack: a walk that stays stuck there is left, without using an exit or the hearthstone.
- Practising stops at the drop time you keep.
- New setting, off by default (Character → Settings → Potions): out of potions while farming, practise in the secret room before stopping, until the day's practice time is used up or the drop time is down to what you keep.
- The bot says how many monsters the assistant killed, and keeps the number in the results.

**Secret room trips**

- A trip from the farm now waits in the room for the next half hour as long as it left before one (10 minutes by default), so one trip shares twice. Before, it waited six minutes at most: after a short way there it shared once and had to make a second trip.
- **Daily chores → Secret room:** the trip from the farm and its minutes are greyed while sharing is unticked, and the minutes now say that the way to the instructor in town is included and that time in the room uses drop time.
- The daily chore's practice is done once a day: later runs only share.
- **Stop** in the room keeps the character there and says so (it used to say it was leaving, and stayed). A later daily chores run with nothing to do in the room goes out of it.
- With nobody to share with, the bot looks again every two minutes; after two farm trips in a row that shared nothing, none for two hours.
- **Daily chores → Secret room** has one list instead of the sharing box: don't use the room, share arnebia only, practise only, or practise and share. Practising no longer needs sharing. Saved settings are carried over.
- The room taken follows why we go: the fullest to share, the emptiest to practise, the least crowded with someone in it for both.
- A player who has just received a share is passed over for the next one.
- The bot gets off its fusion beast on entering a secret room.
- A share is counted only when the game confirms it: one it refused for its cooldown was counted, losing one of the day's five.
- The drop time you keep and **Stop before the next level** are also heeded while the bot waits in the room for a share.
- A room can be named as the game writes it ("... secret room"), and a name no free room has is said.
- With no entry left that day, no more trips; with nothing left to share, the daily chore doesn't go.
- An assistant that doesn't come is asked for again, not announced as "no practice time left"; a way out that doesn't come is asked for again, and said.
- A bag that a town trip takes nothing off ends the practice instead of making the same trip again.
- A run carried on after a cut during potion practice goes to practise without first walking back to its farm.
- What became of each share, waiting and practising are said aloud; being put out of the room by the game is said.
- Practising stops before the next level as well as at the drop time you keep.
- Broken gear that no toolbox can mend now ends the run during a trip to the secret room too. Before, the trip took it for a visit that had failed: the bot walked back to the farm and went on for about ten more minutes.

**Speed fusion: no potion for its empty HP and MP**

- While a speed fusion is on, potions, resting and the low HP stop go by your character's own maximum HP and MP. Before, the bot drank as soon as the beast went on, to fill a bonus that is lost on getting off. A script's `hp_pct` and the **status** reply go by it too, and no heal or support skill is pressed while the beast is on. Danger zones and poisoned maps, where the beast stays on to protect, fill its HP as before.

**Fusion beasts: back on sooner**

- After a fight, a beast goes back on once 8 seconds have passed, instead of 20 (measured in the game: a Swift beast was taken 6 seconds after the last hit). The other waits before a beast goes on are unchanged: 6 seconds without an attack, and 20 quiet seconds before going into a danger zone or Polson Wetland.
- A beast the game refuses is tried again after 10 seconds instead of a minute, then 20, 40 and so on, up to ten minutes as before. The walking assistant starts at 10 seconds instead of 15, up to a minute as before.
- The same goes for going into a danger zone or Polson Wetland when the game refuses the beast. Giving up for low HP or fusion power still waits a minute, doubled each time.
- In a danger zone with no beast on, the bot no longer stands pressing for one: it walks out first.
- A press that changes nothing is made again every 2 seconds, five times, instead of three times about 8 seconds apart: the beast goes on as soon as the game allows it, and a refusal is known after about 10 seconds instead of 19.

**Construction scanner: highlands first, several ways of publishing at once, the report always whole**

- A place that couldn't be read is no longer counted as finished. The scan says how many; a published report ends with "N couldn't be read"; when everything that was read is at 100% but places are missing, nothing is published.
- New checkbox in Tools, Construction scanner: **Highlands first** (off by default, remembered). Every highland entry is listed first, the least complete first, then the Magic Cannon and Supply Camp. It applies to the window, Copy, Publish and schedules; the bot walks as before. When the order differs from the order by percentage, the published report is headed "Gang constructions, highlands first". In a script: `highlands_first=yes` or `no`.
- **Publish as** is now three checkboxes: gang announcement (ticked at first), broadcast and system message. Those ticked are sent one after the other, and the log says which went out, which the game didn't confirm and which weren't sent. Script lines take several kinds too (`publish=announcement,broadcast`, `auto=`, `then=`); "nothing changed" still counts for each kind on its own. Existing script lines and schedules work as before.
- The "Send the whole report, up to 1000 characters" box is gone: a report always goes whole, up to the game's 1000 characters. A schedule whose report used to be cut at 180 characters sends it once more, whole.

**Construction scanner: slow menus, deaths and old announcements**

- The list of highlands that doesn't come (its first page or a next one) is asked again, 3 asks in all. After that the scan stops and says so, and the report kept before stays: it is no longer saved without those highlands. Daily construction and turret firing read the same list, so they do the same.
- An Action menu that doesn't come is asked again, 3 asks in all, and is then reported as such, not as a missing elder's right.
- A late menu of the other camp is no longer taken for the Magic Cannon's or the Supply Camp's percentage: it is closed and the camp asked again.
- Dying inside a highland no longer ends with "couldn't get back from the highland". A run stopped inside a highland can be started again from there: the bot leaves by the Teleportation circle first.
- The "All scanned constructions are at 100%." announcement is now replaced like the other reports, and replaces them. An announcement you wrote yourself that only quotes a report's title is left alone.
- An old announcement counts as removed only once it is gone from the list, and saving what was sent no longer overwrites a scan saved meanwhile by another game.
- The window's Copy says "Copied".

**Settings: farming inside the danger zones**

- **Advanced → Fighting** has a new **Danger zones and Polson Wetland** group: **Farm inside poison, lava and fire zones when protected** (off by default), and the fusion power to **Leave a zone** at (6 to 90, 10; its label says that under 10 is at your own risk) and to **Go back into a zone** at (20 to 100, 100). Polson Wetland uses those two values too, so they can be changed with the box ticked or not.
- A go back value less than 10 above the leave value is raised when you press OK, and a message says so.
- **Copy from another character** and **Reset the fighting settings** leave the group as it is; a character-settings export and import carry it.

**Polson Wetland: farmed only with a protection**

- Polson Wetland's ground poisons everywhere (bursts of 45 % of the maximum HP). A farm of it now goes in only with the Poison Immunity talent, or with the "Fight as fusion beast" choice as a usable Fierce beast; without either it is refused, said once, and the plan goes on. If nothing else could be farmed the run stops where it is, and a character chain leaves that character out of this chain (it isn't marked done).
- With the beast it works by visits, as the danger zones: the trip stops at the door (Fertile Wilds, the sailing port or the water cave), waits there for the fusion power and a quiet moment, puts the beast on, fills HP and goes in. It walks out to the nearest door to Fertile Wilds or the sailing port (never into the water cave) at the leave line (higher when the door is far), at the end of the farm, before a `wait` and at the end of the run. The beast is never swapped nor taken off while on the map. A beast on cooldown (just after a dungeon, say) is waited for (said once) instead of refusing the farm.
- With a window you keep open (**Close windows the game opens by itself** unticked) on the way out, it uses the hearthstone at once, past the window, which stays for you; with no hearthstone to use past it (or the stones box unticked), the window is closed and the bot says so.
- With nothing protecting you (beast gone, talent turned off) it uses the hearthstone first (with the stones box ticked), else walks out; a death there comes back in the city. That goes for a beast lost on the way out, on a crossing or on a farm's trip too; walking on foot, it gets on a beast as soon as one will go on. A crossing or a **Walk to** with too little fusion power waits at the door, and a **Walk to** that ends there puts a beast on at the door (any kind), waiting up to 30 seconds for one that will go on; with none it goes in on foot and says so, then gets on one as soon as one will, without the hearthstone. A beast that expires must last the walk in and back with 3 minutes to spare, and it walks out in time to reach a door with 2 minutes left. A protection never fails: a big hit no monster cast, with the beast or the talent there, changes nothing.
- Without the talent, following and `come` never go to a player in Polson Wetland: they wait at a door they reach without going in (from Marion Sea, the sailing port's; landed there on a beast by a teleport or a summons, they walk out to a door; the hearthstone is for when nothing protects you). A way that only crosses it (to the water cave, or between the sailing port and Fertile Wilds) is crossed on a beast, as any trip is. Stop, Pause and a player's messages say how many minutes the beast still lasts.
- Without the talent, getting unstuck never walks nor pushes into it, and an end place there isn't walked to (the run ends where it is if that is in a safe zone, else on a map without monsters). A keyboard profile applied there never moves the character. If the talents can't be read, a refused farm says so instead of asking for a beast.
- Without the talent, no teleport skill is cast from its ground: the walk goes out first and casts it from the next map, and **Show the route** shows that way.

**Danger zones: farming inside them, only when protected (off by default)**

- A character can farm inside the three danger zones when its settings turn it on (**Farm inside poison, lava and fire zones when protected**, off) and it is protected: the Poison Immunity talent in the Poison Swamp, or the "Fight as fusion beast" choice as a usable Fierce beast in all three (never a Swift, never a beast the bot doesn't know). Without protection it stays out as before, and says why once.
- With the talent: once HP is at 95 % and nothing has taken HP for 20 seconds, the swamp is farmed like any other ground (said once you stand in it).
- With the beast: when a monster is in a zone, the bot waits until the fusion power is back to the go back line (100), the beast off meanwhile (taken off after 15 seconds even while monsters strike), then for a quiet moment (away from the zone's edge, no new monster for up to 90 seconds), puts the beast on outside, drinks red potions up to 95 % HP (without one, being as full as before the beast is enough) and only then goes in. The beast is kept off only while its power refills and, for 90 seconds at most, while waiting for that quiet moment: with none by then, no monster left there or not enough HP, the bot farms on with the beast and tries again later.
- A beast on cooldown is waited for, "auto" passes over a beast the game refused lately while another Fierce one would do, and a beast that expires within 3 minutes isn't taken in.
- Inside, the power, the beast or the talent are read every 5 seconds. It walks out, beast still on, when the power reaches the leave line (10), when the beast or the talent is gone or the beast is about to expire, with a beast also under 60 % HP (at once, even while a low-power walk out waits for a fight to end) or after 45 seconds without a monster there, and before a trip, a `wait` or the end of the farm. The beast comes off outside; after low power it stays off until the power is back. A protection never fails: a big hit no monster cast, with the beast or the talent there, changes nothing.
- On the way out, a monster that blocks the way is fought (only that one, and only while protected), and those fights don't use up the walk's 40 seconds before the hearthstone (2 minutes at most in all).
- While a zone needs the beast, nothing else in the bot swaps it or takes it off, and while the power refills or is kept for a zone, no beast that costs fusion power goes on (a free Swift still may). Stopping inside moves nothing; Stop, Pause and a player's messages say how many minutes the beast still lasts.
- A treasure chest in the zone being farmed is opened like any other; when there is a reason to leave, it waits.
- **Walk to** goes to a cell inside a danger zone when **Farm inside poison, lava and fire zones when protected** is ticked and you are protected there (Poison Immunity in the Poison Swamp, or any fusion beast that is on, the Swift it rides included, with fusion power over the leave line). The zone is open for that walk only, and no beast is put on for it. If the protection goes, it walks out and stops at the edge. Ending inside, it says where you are and how long the beast still lasts: leave the zone yourself. Without protection it stops at the zone's edge and says why. Only the Walk to window goes in: a script's `go` and a message's `home` stop at the edge (`home` says so).
- With nothing running, a message's `home` back to a farm begun on Polson Wetland, without Poison Immunity, waits at a door of the map and says why, as `come` does, instead of walking in and staying there; a talent turned off on the way keeps it out too.
- Turning Poison Immunity on while the bot farms the swamp on a beast switches to the talent: the fusion power no longer matters.
- When a run farmed inside a danger zone or Polson Wetland, the results and the spoken summary say how many times the character went in, the time inside, and, when some did, how many of those visits ended for low fusion power. The walk out of Polson Wetland now counts in the farming time too.

**Danger zones: the bot stays out of the three that cost 45 % of the maximum HP**

- The hearthstone is the bot's own way out of these zones and of Polson Wetland, so it follows **Use teleport stones and the hearthstone from the bag in routes and when stuck** (unticked until you tick it): unticked, the bot walks out, never using a stone, says it did not use the hearthstone, and leaves the character to you if it can't walk out - even with nothing protecting you.
- The bot no longer plans any step in the Poison Swamp of Margit Rainforest, the lava lake of the volcanic cave or the bonfire in the courtyard of Black Forest (each hit there takes 45 % of the maximum HP). The swamp and the bonfire are also closed one cell wide around, the lava as it is (its bridges are narrow). The ready patrol loops of these maps are moved onto the open ground when a farm starts.
- If a game update moves one of these zones (more than 5 % of its cells), the bot says so once a run, naming the zone and the map, and ignores that zone instead of walling off the wrong ground.
- A character that finds itself in one of these zones anyway (a run started there, a teleport, a monster's pull, a step by hand while paused) is walked out at once by the shortest way, and the bot says so; it uses the hearthstone if walking fails. A window you keep open (Close windows the game opens by itself unticked) doesn't hold it there: the hearthstone takes it home past it, or, with no hearthstone, it is closed all the same and the bot says so. If neither works, it says so at once, ends the run and leaves the character to you, never walking it again (a farm, a trip, a follow, the way to the run's end or the After farming list; a character chain stops and says why). It doesn't fight with it any more either (at most it drinks potions and heals while the run ends), and its fusion beast stays on. A big hit that no monster cast next to the swamp or the bonfire moves it further off.
- Nothing walks into these zones either: on those maps a melee character presses its attacks from where it stands once in reach, instead of walking to the monster's spot (it walks up on safe ground first), no leap or charge lands next to one and no Escape jumps back into one, a monster standing deep in one is left alone even while it attacks, following a player who stands in one waits at its edge without teleporting there, and `come` answers from the edge. Shots still pass over the swamp and the bonfire.
- After a death in one of these zones the character never comes back on the spot: with Resurrection Crystals ticked it comes back at the start of the map with a crystal, otherwise where it would have before (a follower: on the map, unless the player it follows says otherwise). After your Stop inside a zone nothing moves: the bot only says where the character is.
- When every monster left that the farm could fight stands in a danger zone the bot keeps out of, the no-kill warnings now also say "the only monsters left are in Poison Swamp" (with the zone's name), at each retry and when the run stops.

**Follow-up: less strict where it did not need to be**

- Scripts, `market buy`: leaving out `max=` is still refused, but `max=0` written out now means no price limit. It buys exact item names only, unless the new word `partial` is added to accept lots whose name just holds the words.
- Scripts, `hold` now accepts up to 24 hours (86400 seconds), like `wait_until`; holding a key combination is still refused.
- A settings file that holds only some of the choices can now be imported. The question before the import says that every choice the file leaves out goes back to its default value, and what the file does name is taken as written (a file that names `attack_keys`, `hp_key` and `sheet_every` together, as every saved profile does, is read as a saved profile and brought up to date). A file with no choice in it (nothing of a character, or only what one character learned, such as its hearthstone place), the application's `settings.json` and a plan are still refused.
- Arabic and Persian digits are accepted wherever you type a number: `wait`/`go` minutes in private messages, script limits (`keep_drop`, `keep_level`, `max=`), plan cell lists, team ids, map numbers, phrase slots, schedule times and sound IDs. Superscripts such as `²` and numbers that mix two scripts are still refused.
- Settings: Remove of the agent works while a bot is running; Install also works, and only does not close the open games while a bot is running (it tells you to close and restart Mist World yourself).
- Updating while a bot, a character chain, a transfer or a run waiting to carry on is going no longer just refuses: Uncle Farmer asks (No is the default) whether to stop everything and update, stops it as Stop every bot does, waits up to a minute for it to end, then goes on with the update.
- A key the bot always presses (choose in a dialog, close a dialog, discard, action menu, teleport) left empty in Advanced no longer blocks OK: it goes back to its default and the window says so. A saved or imported profile with an empty one gets the default too.
- Gathering: when the way to the outside place you named fails, it is tried a second time before gathering stops; when that place is no longer in the list, the switch to another place is announced aloud.
- A potion you chose by name that runs out is no longer replaced by another potion of the same kind: it is announced once that the chosen potion is used up, and running out of THAT potion counts as running out of potions: the run stops, or a restock trip brings it, even when other potions of the kind are left.
- At the end of a run, the Dungeons tool hands the team over again; walking jobs and scripts without a farm still do not.
- Potion Maker and Craft equipment: the "no most price" question is asked only for the materials that have to be bought, not for those the bag already holds enough of; Potion Maker says aloud, once per recipe, when a recipe is made from the bag alone because its price page couldn't be read.
- When another of your characters comes into the game during a run, the end of the run leaves them alone: their experience card is not paused, their beast, pet and medals are not touched, and their bag no longer counts in the run's results.

**Updates: the small program that restarts Uncle Farmer no longer fails in silence**

- When `bootstrap.exe` cannot repair, update or start Uncle Farmer it now says so in a message box, in English and in French, that a screen reader reads
- A repair copy that cannot be started at all (missing or locked, for example by an antivirus) no longer keeps Uncle Farmer closed after a finished update, or one that had not yet changed your files; an update left half done is still reported
- An update copier that crashes is followed by a repair and a restart of Uncle Farmer, which says what happened
- During a long update or repair it beeps softly, after 10 seconds and then every 5 seconds
- Uncle Farmer installed under a folder that is a link or junction (`C:\Games` leading to another disk) now opens and updates; the installation folder itself and everything in it must still be real files
- Updates now replace an older `bootstrap.exe`; these improvements apply from the first time the new one runs
- The update log now records how long each step of an update takes

**Signed updates: the tools**

- For whoever releases: `sign_release.py` makes a password-protected key and signs a release zip, `verify_release.py` checks a zip against its two signature files, and `docs/UPDATER_SIGNING.md` says how keys are made, backed up, replaced and withdrawn
- The app checks the release's signed manifest (Ed25519, in plain Python, no new library in the app), then the zip against it, then each unpacked file, before the new version can run

**Files shared between versions keep what a version doesn't know** (untested in game)

- Saving the schedules, the character chain, the Arnebia transfer's settings and state, the market's "my list" and "my sellers", the Before/After farming lists, the chat filters, the private messages' reply and goodbye lists and the shortcuts file no longer loses what a newer version (or another copy of Uncle Farmer sharing the folder) wrote in it: keys this version doesn't know, in the file, in a row, on a step of a Before/After list or inside the Arnebia transfer's action in hand, and rows or lines it can't use stay in the file, where they were, and are never loaded or run
- A step of a Before/After list for a tool this version doesn't have stays in the list too: it reads "Enabled, but this version doesn't have this action", and when a run reaches it, it says so and goes on (a step set to Must succeed stops the list, as any failed step does); the Autopilot's script of the day leaves it out
- `shortcuts.txt` keeps your own comments, its blank lines and every line that can't be used when it is saved from Keyboard shortcuts; they are said again at every start until you correct or remove them. Only the action you changed gets its line replaced (the old text of a line that couldn't be used is kept above it as a comment), and the actions the file doesn't name yet are added at the end. A line of an action that has another line further down (an action named twice takes its last line) becomes a comment, so a duplicate is no longer said at every start
- The reply and goodbye lists keep your own notes (blank lines, lines that start with `#`) when you save them from Private messages
- The learned landings, the shared keyboard layouts, and today's chain marks, chores and collection purchases keep the keys they don't know too (a new game day starts a fresh file, as before)
- A file this version wrote, or one with nothing it doesn't know, is saved with exactly the same bytes as before. A file another program holds for a moment is waited for (a few seconds) and then, if it still can't be read, written from what Uncle Farmer holds (the log says so), never refused; a broken file, or one of another shape, is copied aside as `.corrupt` before it is written again

**Files saved in Notepad are read, and every file of the app is pinned by tests** (untested in game)

- A plan saved in Notepad as "UTF-8 with BOM" was listed in the Plans tab but could not be opened or run; it opens now, as an import of it already did
- The learned dungeon entrances, the learned item weights and landings, the last construction scan, the day's chores list, the Buy collection items tool's purchases of the day and the private messages' reply lists now read a file saved with a byte order mark; before, they took it for a broken or an empty file (the learned ones were set aside as .corrupt and begun again) and the reply lists took the mark for part of the first reply
- The players' names file is set aside as .corrupt, before it is written over, when it holds JSON that is not its table (a list, an object with no servers)
- New tests (tests/test_freeze_files.py, test_freeze_learned.py, test_freeze_windows.py) read and save every kind of file the app keeps, and press OK in every window that edits one, so that no later change can lose or alter what you saved without a test saying so (CONTRIBUTING.md says how they work)

**Deleting a plan, a script or a keyboard profile that something still names: what names it is disabled, not deleted** (untested in game)

- Before a plan or a script is deleted (Plans tab), or a keyboard profile (Keyboard Manager, also when another scope or class stops sharing it), Uncle Farmer looks at what still names it: the schedules, the character chain, a character's Autopilot day, and the Before farming and After farming lists. The question lists them in groups (what will be disabled, what stays as it is, and the scripts that name a keyboard profile, which can't be disabled), and the answer is No unless you choose Yes. Where a place can't be read, the question says so
- What named it is **disabled, not deleted**, instead of failing in the night: a schedule is turned off (its time, days and history kept), a character chain row is left out for the day before the chain changes the game's character for it, an Autopilot day that runs a plan loses its daily start and its window starts on "(choose a plan: ... was deleted)", and a step of a Before or After farming list is turned off. A step that was set to stop the run if it failed stops doing so, and the question and the box say it. A script that names a keyboard profile is your own text: it is never changed and still stops at that line
- New **Run, Disabled items** window (also in the game's Run menu) lists them, one sentence each, with **Enable again**, **Choose another**, **Open where it is set** and **Keep disabled** (asks first; a chain row and an Autopilot day have no switch of their own, so they can't be kept disabled). A second group lists what names something that isn't there, left by an older version. Uncle Farmer reminds you how many items are disabled when it starts
- Making the plan, script or keyboard profile again with exactly the same name enables again, by itself and saying so, what its deletion had disabled (never something you had turned off yourself); a schedule that is on again counts from that moment, and a "once" schedule whose day has passed stays disabled and says why, once
- Saving a plan or a script under a new name makes the schedules, chain rows, Autopilot days and list steps that named the old name follow the new one, and says what followed
- The character chain window has a **Change...** button (and Enter on a row) that changes what a row does and keeps its place; a disabled row is repaired that way
- A chain row whose plan is not there but that was never marked (left by an older version, or the plan was deleted by hand) is treated the same way: **Change...** on it starts on "(choose: plan X doesn't exist)" and will not turn it into the Autopilot day by itself, the chain's list says "(the plan doesn't exist)" beside it, and a plan that differs only by its capital letters is found under its own name. The Autopilot window does the same for a day whose plan is not there: it starts on "(choose a plan: ... doesn't exist)" with a note on why, and Save asks for a plan instead of keeping the last one run or the first
- New optional keys, ignored by older versions: `lost_item` on a schedule, a chain row or a list step, and `autopilot_lost_item` in a character's file (never exported or copied to another character). No existing key changed
- New menu entry **Disabled items** in the Run menu (Alt+B in English, with its own letters in French, Roman Urdu, Spanish, Portuguese and Turkish, picked so no Alt letter repeats)

**Every list has the same keys and the same menu** (untested in game)

- In the plans and scripts, a plan's farming spots, the Before and After farming actions, the schedules, the character chain, the disabled items, the supplies and the bag's sort lists, the Sound Silencer, the gathering, daily chores and craft equipment lists, the chat filters, the Keyboard Manager's bindings, the market's items, the keys the bot presses and the keyboard shortcuts: **Enter** does the list's main action, **Delete** removes (it asks first where the removal is saved at once), **F2** renames, **Ctrl+N** adds, **Alt+Up** and **Alt+Down** move, **Alt+Left** and **Alt+Right** move to the list beside (the bag's sort lists, the Sound Silencer), **Ctrl+Space** turns on or off, and the **Applications** key or **Shift+F10** opens a menu holding every action of the list with its key beside it. Every button stays where it was
- Actions that can't be used now are greyed out in the menu; pressing their key says so ("Move up can't be used now.", "The list is empty.") and changes nothing. A removal, a move and a switch are said aloud ("Removed: ...", "Moved to place 2 of 4: ...", "Turned off: ...") unless the window already says it; the list and the details that follow the selection follow the chosen row, as they do for the arrow keys
- A list's context menu (Applications key, Shift+F10 or right-click) now holds every action of the list, not only some of them; in the bag's sort lists and the Sound Silencer the "Move to ..." entries are in it. A turret's target or random gang can be turned on or off with Ctrl+Space (fire at a highland even when occupied)
- Every entry of these menus has an Alt letter, and a few translated letters moved to make room (see the Alt-letter item below)

**Shift+Delete in the Games list says what it did, and the same action is in the menus** (untested in game)

- Shift+Delete still closes the selected game at once, with no question. It now says "Game closed by force: <character>." once, after the game's program has really ended, then "Stopping" when a bot was running there. The run's own lines about the lost connection are not spoken on top, and the bot stopped this way is not opened again by itself
- New menu entry **Force-close this game**: the last entry of the game's menu (Applications key) and an entry of the **Game** menu. A menu entry is easy to choose by a slip, so both ask the same question as **Delete** (the answer is No unless you choose Yes). A key you give to this action in File, Keyboard shortcuts asks too, and the warning shown for such a key says "closes a game by force, after a question" (for a key that works in Uncle Farmer's windows only, "closes the game selected in the list by force": no game is ever in front for it). The question, its title and the failure now use the words of the entry ("Are you sure you want to close this game by force?", "Force-close game", "Couldn't close ... by force") instead of "kill"
- Nothing is asked or done when there is no game selected, the game is already being closed, or the game went while the question was open

**The Sound Silencer's list comes back after a script's sound_mute** (untested in game)

- A script's `sound_mute` replaces the game's whole list, the saved rules included, as before; now the saved list is put back on that game when the script that muted ends, however it ends (finished, a stop rule, Stop, an error, a lost connection or Uncle Farmer closing), after its `on_stop`, and the log says so. It no longer stays replaced for good
- A script used as a Before or After farming step is a script like any other: the list goes back when that step ends, so a mute set by a Before step does not cover the farm that follows. To mute a whole run, put `sound_mute` at the top of the script that farms, before its `farm` line (below its `login` line if it has one: `login` must stay the first line); for a plan, use **Save as script** in the plan editor and run that script; with Run, Autopilot, choose "One script of the day" (its steps are lines of that script, so a step's mute lasts to the end of it); or save the sounds in the Sound Silencer
- A Save in the Sound Silencer while a script holds the game keeps your list and applies it when that script ends; the main window says so. A game whose saved list could not be put back is tried again every few seconds and said aloud if it keeps failing
- With no list saved, a game that a script left muted (Uncle Farmer closed in the middle of the run) is now told "no muted sounds" once when Uncle Farmer sees it, asked again a few times if the game is slow to answer, and never reported to you. The game's sounds play again; a game that never muted anything is not affected
- A script that never uses `sound_mute` leaves the Sound Silencer alone

**Items with no rule: "touch only what this run picked up" now works in Gathering, and is off until you tick it** (untested in game)

- The box (Character settings, Advanced, Other) is now off until you tick it. It used to be ticked by default and had no effect, so it is unticked once in every saved profile, and in an imported settings file made before this change; a box you tick after that stays ticked. With it off, Gathering sells and stores as before
- With the box ticked, Gathering's sales (full bag, "Always sell the gathering before going outside", the end of the run) and its storehouse mode sell or store only what the run picked up. An item you never set a rule for that was already in the bag when the run began stays, however much of it there is, and so does the part of an item you bought or took out of the storehouse during the run. Items are told apart by the game's item number, not by name
- Whatever stays is said once with the remedy (give the item a Sell or Store rule in Bag and supplies, or untick the box). A rule you chose is never limited. A sale you ask for yourself (Tools, a trigger list, a script's `sell_collection`, Buy collection) still sells the whole bag
- With the box ticked, when the bag can't be read to tell what the run picked up, only the items you chose a rule for are sold or stored that time, and it says so; the items with a rule are not held up by it
- A run keeps its own start of the bag across a lost game or a restart of Uncle Farmer; a run you stop and start again begins from the bag as it is then

**Hearthstone and stones: the box is respected when a walk is stuck** (untested in game)

- **Use teleport stones and the hearthstone from the bag in routes and when stuck** (Advanced, Travel) is now the one box for them, and it is unticked unless you tick it. Until now a stuck walk used the hearthstone whatever the box said: tick it to keep that rescue. Ticked, a walk that is stuck again and again tries the hearthstone as its very last way out (never in a town, a dungeon or a wedding hall). Unticked, the hearthstone is never used to get unstuck: the walk ends the run and says "stuck near 12,5; the hearthstone was not used because ... is unticked"
- How the run ends follows your end setting, and it is not changed. With the usual one, **Where the run started**, the bot walks back, or to the nearest map without monsters when the way back fails, without the hearthstone: a character that can't walk out stays where it is, possibly among monsters. The box **To end on a map without monsters, go home with the hearthstone first** only matters when the run ends on a map without monsters. A hearthstone you asked for by name (the end "Home, with the hearthstone", a script's `hearthstone` and `use`, the "go to town" choice of When HP stays low, a trusted player's `home`) is another choice and does not depend on the box
- The label of the box changed, so the Spanish, Portuguese and Turkish labels were rewritten with it

**The arnebia reserve now limits buying potions, and the bot says so** (untested in game)

- The supply restock keeps the **Never spend arnebia below** reserve (Character, Bag and supplies, Supplies; 20,000 unless you changed it; 0 buys as before, the same number the tools use) for potions: a trip is made only if the arnebia above the reserve pays for at least one potion, and what is bought is cut to what it pays for, never all or nothing. The bag is read again at the shop, so a fare or money spent on the way counts. Food, toolboxes, pliers and the Hearthstone are bought as before; the storehouse and a script's `buy` command are not held back
- When arnebia stops a purchase it says so, for example "not restocking Large Red Potion: the arnebia reserve would be used (20200 arnebia in the bag, 20000 kept, 450 each)": in the log every time, aloud once per potion in a run (every time for Restock now), with one spoken line for several potions held for the same reason and the place where the reserve is set said once. A reduced purchase and the "still short after restocking" line say that the reserve limited it, and a run that stops for lack of potions says "red potions can't be refilled: the arnebia reserve would be used"
- There is no smallest purchase: a character that holds its arnebia at the reserve makes a trip for a single potion each time it earns the price of one, and the fare of the trip is not held back by the reserve (if it takes the little that was above it, nothing is bought and the bot says so)
- When the game sends no bag, the bot can't tell how much is above the reserve: it makes no trip for the shop, says "your arnebia couldn't be read, so the reserve can't be kept" once, and looks again at its next check (the storehouse is still tried); this does not count the potions as out of reach, so it does not stop the run
- When several supplies are short at once and the reserve applies to one of them, those already at or under their "refill when fewer than" amount are served first; with the reserve at 0 the order of your list is kept

**Show the route counts what the walk counts** (untested in game)

- **Show the route** and the real trip now use one calculation: the stones, the hearthstone and the Arnebia in your bag and your class's teleport skill are counted as on the trip, with the rides above your last character sheet's level left out. Under the route it says what was counted ("Counted from your game: ..."), what your settings left out ("Not used, because ... is unticked: ..."), that a ticked **Walk whenever the maps connect on foot** with a way on foot found takes no ride, stone or skill, and that an unreadable bag or skill, or a hearthstone whose place isn't known yet, is not counted
- If another character has come into the game since the window was opened, the route is that character's, with its own settings, bag and skill, the first line says whose it is, and **Go** starts nothing until the character you opened the window for is back. A ride or a map change in progress says to wait; in a dungeon or a gang base the route is the first step, out of it
- For a dungeon entrance the route goes to the entrance's map as the walk does, and the last line says what the walk then does (walk up to the NPC at its cell, or look at each entrance the game marks for the circle)
- Each press says "Working out the route..." and reads the game in the background, so the window stays usable when the game is slow; the box fills and takes the focus when ready, and a route for a place you have since left is dropped
- If you moved on while the route was being worked out, it is read to you instead of taking the focus from where you are (the first line of it), and a failure is said the same way; if you changed the place meanwhile it says so ("The place changed while the route was worked out: show the route again.") instead of ending in silence

**Cut during a script's on_stop block: carries on with what is left of it** (untested in game)

- A run cut off while the `on_stop` block of its script was running (the After farming steps of Run, Autopilot's "One script of the day" are in one) carried on wrongly: it ran the script's lines again and then on_stop from its start. It now carries on with what is left of the block, without the steps that were done; the line that was under way starts again, and the run ends the way it would have (the end trip, the After farming list). One exception stays as it was: when the script had ended on a problem and the game is then found frozen, the server dead or the game gone as the end began, the script carries on from where it was and its on_stop runs again after it
- A stop time that falls inside a Before step's on_stop is still due afterwards instead of being used up
- The place the run keeps every 20 seconds can no longer be written over the one kept as on_stop begins (or ends) when the two meet: the row read while the script's lines were ending is dropped, and the next one is kept
- Rows saved by this version carry a new `on_stop` key in the run's saved place; an older version reading one skips the script's lines and runs on_stop from its start, which is better than before

**Importing character settings: plain refusals, and one new limit** (untested in game)

- A file that is the application's `settings.json`, a plan, or a plan's export is refused with a message that says what it looks like and where a file that can be imported comes from (Character, Export character settings; Import in the Plans tab's menu). A file saved by Notepad as Unicode is read; a file that isn't text says how to save it as UTF-8; an empty file or one that isn't valid JSON says so, with the line and column where the text stops making sense, instead of the parser's English
- New refusal: a file with objects and lists nested more than 64 levels deep is refused as "this isn't a character-settings file". Such a file was accepted before up to a few hundred levels and could leave a profile that no longer loads; no real profile or export nests more than a handful of levels
- The question before an import names the exported character (not a file name or an internal key), says that an import replaces every choice of the character and keeps its own scan, learned hearthstone place, gathering places, saved account and the Autopilot's daily schedule; the guide says a bot already running keeps the choices it started with
- Importing a saved profile of a character with an id names that character as the source, with no extra destination named after the file

**Labels and help texts that now say what the bot really does** (untested in game)

- Death number: "Stop after too many deaths" is now **Stop at a death number I choose**, and **Deaths before stopping** is **Stop at death number**: with 3, the 3rd death ends the run. The number isn't applied while the character follows a player (`follow`), and is still applied for a character called with `come`
- XP loser: the two modes read "until the next level needs at least this much (a goal in total)" and "lose this much experience on each pass (each time the tool runs)"
- "Fighting settings" became **Attack settings and skill use (not the keys, PK mode, deaths, low HP, corpses, bosses or chests)** in Copy from another character and its report lines, and Team settings says "(not Team Monster Hunting)"; the Team Monster Hunting group starts with a read-only note **When it is used** (one more Tab stop on the Team tab)
- "DETERMINISTIC" is now **Must succeed** on Before and After farming actions (the file key `deterministic` is unchanged); "Pet Rice Roll, or the pet food in Character, Settings" is **The character's usual pet food**; "Stop after this many stuck walks in a row" says what the bot then does (**Try every way out after this many stuck walks in a row (stop only if none works)**); the Enhancer's give-up box and Buy collection's sale ("Sell all the bag's collection of the kinds bought ... except what you keep") say what they sell and when
- "End the run with the hearthstone" is **To end on a map without monsters, go home with the hearthstone first (off: walk there)**, and "End on a map without monsters" lists when it applies; medals, talents and the daily chores say "a plan or script that farms" and "by itself"; the corpse boxes show the real number of steps; the readings the agent can't do (character sheet, MP, attack keys) say so; the export message lists what the file holds and what it doesn't; the bag-full box says crafting and gathering outside use it too; "That command is turned off in Uncle Farmer's Private messages settings."
- These labels are new texts, so their translations were redone together in French, Roman Urdu, Spanish, Portuguese (Brazil) and Turkish (the Spanish, Portuguese and Turkish ones need a native reader's look). The user guide, the script help and the quick guide were corrected the same way

**The Alt-letter test sees everything a player can reach** (tests; letters changed)

- The Alt-letter test now builds each window in each state it can be in, every menu (the menu bar, a game's menu, the list menus and the hand-built popups) and every message box, in English and in French, Roman Urdu, Spanish, Portuguese (Brazil) and Turkish, and fails with how to register what it missed. It found Alt-letter clashes that had been there for a long time (the Pause button against the Game menu, the bag's Move to menus, the messages page), which are fixed in the translations
- English letters that moved: **Restock now** (Tools) is Alt+W, **Sound Silencer** (Tools) is Alt+N, and the Sound Silencer's popup entries **Move to Sounds List** and **Move to Mute List** are Alt+S and Alt+M. In the translations a few letters moved too, for example French Activer/désactiver (now Alt+C), Roman Urdu "Rakhne mein le jayein" and "Bechne mein le jayein", Portuguese "Mover para descartar", "Mover para vender", "Adicionar item", "Entrar de novo agora" and "Continuar", and Turkish "Zindanlar" and "Takım davetlerini kabul et"
- A box may still go without a letter; the test lists the boxes and buttons that could have one and never fails for it

**More boxes and buttons can be reached with Alt plus a letter** (letters changed)

- 38 more check boxes and buttons have an Alt letter, in English and in the translations: the eight channel boxes of Chat settings (Team, Gang, Nearby, Map, Global, International, Private channel, Notices), the seven days of a New schedule, the "Set when to drink myself" and "Set the time between potions myself" boxes of the HP, MP, Pet HP and Pet MP potions (Advanced, Potions and Pets, and Character, Travel and pets), "Feed the pet a Rice Roll", "Look for a chest the game announces on the map" and "When nothing is killed for a while, try elsewhere, then stop" (Advanced, Fighting), "Enable Team Monster Hunting" and "Subscribe to Team Hunting" (Character, Team), "Always sell the gathering before going outside" (Gathering), the Gem Maker's leftover shard box, and the Save button of Autopilot, Hunting bounties and the XP loser
- The potion timing boxes of HP and of MP read the same, so each kind has its own letter on a page: **Set when to drink myself** is Alt+M for the HP potions and Alt+W for the MP ones, and **Set the time between potions myself** is Alt+B and Alt+P
- Spanish and Turkish keep the English letter, written in brackets at the end when the translated words don't have it ("Lunes (&M)", "Cuma (&F)"), as their other Alt letters do; French, Roman Urdu and Portuguese (Brazil) take a letter of the translated words (French takes é for "Subscribe to Team Hunting", as "Éviter les zones d'élite" already does). The words of every translated text are the ones it had before
- **Subscribe to Team Hunting** (Alt+B in English) was only in English and French: it is now also translated into Spanish ("Suscribirse a Team Hunting"), Portuguese (Brazil) and Roman Urdu, whose pages already use b; Turkish still shows the English text, with its letter. A translated text may go without its Alt letter when no letter of its words is free on its page (Spanish "Suscribirse a Team Hunting" has none), never with a letter another box of the page uses
- Some boxes still have no letter. The experience cards (their names come from the game), "Copy from another character...", "Fight monsters another player is already killing", "Stop if broken gear can't be repaired" and Save in Gathering have no letter free on every page they are on. **Return Leadership to Original Leader Between Encounters** could only take b on the Team tab, which goes to **Subscribe to Team Hunting** (a letter reaches one box). Save in Daily chores and Dungeons could only take v, the letter of the Save that Autopilot, Hunting bounties, the XP loser and Transfer already share, and that text is translated "Enregistrer" in French with the letter i, which those two French pages already use. The Close buttons of Chat and Script are left without a letter on purpose, like the standard Close buttons
- The Alt-letter test lists the boxes and buttons that could have a letter, in each language (run it with `-n0 -s`); it never fails for it, and says when only the translation could take a letter and there is nothing to do

**Treasure chests: chosen again at once, and no five minutes of giving up**

- Players race for a chest, and the bot chose **Open the chest** once: a chest still there two seconds later was left alone for five minutes. It now chooses again at once, three times in all (with **When menus do nothing** ticked, the second and third with the arrow keys and Enter). A fight or a boss comes first, and it goes back to the chest right after
- A chest that still won't open, or that the bot can't talk to, is left for 20 seconds, then tried again for as long as it is there. While something is attacking, a chest the bot couldn't talk to is taken up again right after the fight, and left for the 20 seconds only the third time
- A chest that is gone by the time the bot would choose in its menu is not chosen, nor counted as opened
- Why a chest didn't open ("Chest didn't answer") is spoken once for that chest, not at every new try; the log keeps every line, and other warnings are spoken as before
- A chest seen earlier that the bot couldn't get to is kept, instead of being reported as opened by someone else
- A chest counts as opened only when something reached the bag (arnebia, items or equipment) since just before **Open the chest**. With nothing gained it isn't counted, and the bot says "the chest gave nothing: someone else opened it, or your level is too high for this area". When the bag can't tell (it couldn't be read, or what came in may be from something else), a chest gone right after the choice still counts. On a slow game, a chest that leaves a few seconds after the choice is now counted when its loot arrived
- The game's line that a chest was opened doesn't say which one, so it no longer writes off a chest the bot chose **Open the chest** on in the last 20 seconds and can't see: with nothing new in the bag, that chest is still gone back to
- A chest that goes after the bot's own choice and gives nothing isn't reported as opened by someone else by the chest search, nor counted when the search decides whether a map's chests go too fast to look for
- A chest opened as soon as it came into sight, before the bot had read the game's line about it, is no longer timed by the chest search as one the others opened, and no search starts for it
- A chest no longer takes over the pause, the tries or the line already spoken of a chest on another map

**Teleport skills: a skill that is on no key**

- A teleport skill opened from the bag's skills panel first closes any window or text box, checks that the cursor is on the skill's row just before pressing the key, and says aloud when no menu opened and when the skill is left out of the trip
- A panel that can't be reached, a window that won't close, a cursor that moves, or a skills list that can't be read is another try (three tries, then the skill is left out of the trip) instead of leaving that place out of the trip at once
- The bag goes back to the items panel when the panel it was on could not be read
- The user guide no longer says the bot puts a teleport skill on an empty key for a trip

**Menu choices: read errors no longer stop a run, and every failure says why**

- A menu choice no longer stops a run for good when the agent says it could not even read the game (busy, connection closed, window missing): nothing was chosen, so the run goes on by the keys or reconnects. Any other error from the game still stops it, because the choice may have gone through
- A menu that was sent again between reading and choosing is read again (twice at most) instead of failing with "couldn't move to the menu entry"; a menu of another step of the NPC is never chosen in
- A menu that was empty while waiting for its entry and was replaced by the real one is followed
- Every choice that cannot be made now says why (text box open, no menu, menu closed or changed), and a menu left open by a failed key walk is closed again; a text box or a replacement menu is never closed
- More agent tests for the `choose` command

**Update checks: GitHub's quota wait read against GitHub's clock**

- The wait GitHub asks for after too many update checks is read against GitHub's own clock (the `Date` of its answer), so a PC clock that is ahead or behind no longer shortens or stretches it; a wait is never kept longer than an hour (a longer saved wait from an older version is ignored), and absurdly large header values give a wait instead of an error
- The "try again" message says the wait in words ("less than a minute", "2 minutes") and is translatable

**Logs and reports: nothing lost, only the days asked for**

- A run's crash falls back to `errors.log`, and a character's log lines to the day's log, when the character's own file can't be written; a character name with a broken character no longer stops the report from being prepared
- Help, Prepare a report: a character's log holds only the lines of the chosen days; old startup/close/update logs of a past version follow the chosen days; the README says names and ids are in file names too
- An update that failed is found in either update log
- The night report tells apart two characters of the same name on different servers, and no longer drops the runs and walking of two characters that share a name
- The user guide, the scripting guide and the contributing notes describe the character logs, `errors.log` and the updater log as they are now

**Gathering and corpse harvesting: fewer silent endings**

- The Gathering report says "gathered at ..." whenever the skill was cast there, also when the run ended with a full bag, a move off the spot or a death, and when the last cast and the end came in the same second
- When the character level can't be read, Gathering (and Check only) says so instead of telling you to add a place
- A place you named that can't be walked to is said, and no other place is used; one the game refuses still gives way to another, and a named place that is no longer in the list gives way to the best automatic place
- Corpse harvesting no longer waits 2 seconds every few seconds when a fresh character sheet never comes: after 3 tries it says so and tries again in 5 minutes
- "Only maps for my level" says when no map has monsters for your level and keeps the list

**Equipment Enhancer: only pieces in the bag**

- The Forger answers "The equipment you are wearing cannot be enhanced" to a worn piece, so the Equipment Enhancer now takes only the piece in your bag, by its own number in the Forger's list: never a worn piece, never a broken one. Pieces of one name that are the same in quality and level are interchangeable (the first the Forger lists is enhanced); if they differ, the pieces that have already reached your goal are set aside first: when only one is left below it, that one is enhanced (a +12 and a +3, the goal +12: the +3), and when several that differ are left, none is touched and it says so. If only a worn piece bears the name it says to take it off first, and if the game still refuses a piece it says so, spends nothing and goes on to the next piece
- The Enhancer's list says where it comes from (the last scan of your bag), says when there is no scan or nothing to enhance, marks names whose bag pieces differ, and keeps a choice made earlier that the scan no longer offers (marked "chosen before") instead of dropping it unseen
- The scan keeps the quality of the bag's gear, and a name ticked twice is enhanced once
- A single piece in the bag is enhanced even when the game left its quality or level out (there is nothing to tell it from); two such pieces are still left alone
- When a scan made before the quality was kept lists several bag pieces of one name, the list marks the name as pieces that can't be told apart and the note says to scan again

**Typed and received numbers, sales and chest loot: small fixes**

- Text a player types or the game sends is read as a number only when it is made of the digits 0-9: `wait ²` from a trusted player gets the usage text, and a phrases line, a plan cell list, a team list, a chat room or a menu answer holding such a digit no longer raises an error
- A run ended by a file error writes its trace to the character's own log (the common `errors.log` only when there is none or it can't be written); the run still counts as the game lost
- A script's `mp` is -1 when the character sheet has no age, as for the bot's own MP reading
- A sale made while the bag could not be read says "could not check the sale" and no number, instead of "nobody I know buys it" and storing what was already sold
- A chest's loot line keeps the game's spelling of an item when the second bag reading fails

**Test and documentation upkeep after dev's recent changes**

- Gathering no longer fails on a character sheet whose level is missing or not a number: it says the level couldn't be read
- The simulation's level cap no longer limits the gathering destination test
- `CONTRIBUTING.md` asks for the character's log from `logs/chars` with a bug report

**Translations: import errors, language setting, and small fixes**

- Import errors for plans and character settings ("this isn't a plan file", "the plan has an invalid field: ...") are now translated, with a separate sentence for one field and for several
- After changing the language in Settings, the "Restart Uncle Farmer" message is shown in the language you were reading, not the new one
- If the saved language's catalog can't be found, Settings keeps it selected instead of showing English and saving English on OK
- `--strings` keeps a translator's header names (Last-Translator, PO-Revision-Date...) in their usual capitals, and finds texts written `i18n._("...")`
- Tests check that every refusal message of the plan and character-settings import goes through the translation, and that every shipped `.mo` is the compilation of its `.po`; CONTRIBUTING explains the standard-buttons catalog and shortcut letters
- Translations: Portuguese (Brazil) and Roman Urdu texts that were left in English with a moved shortcut letter are translated; the French and Roman Urdu messages about stopping a chain or transfer name the Stop button as it is called

**Translation files: safer reading and writing**

- `--strings` gives a translation back when its text returns (it used to leave it in the `#~` lines), keeps a translator tool's `#, fuzzy` guesses in the file (flagged, never shown in the app) instead of deleting them, and still reads a fuzzy-flagged header
- A damaged translation file (unknown charset or plural rule) no longer stops Uncle Farmer from starting or from opening Settings: that language is English or not offered
- The end-of-run report and the failed-errand lines survive a translation with a wrong `{name}` field, including `{n.x}` or `{n[0]}`
- The chat's 12-hour time always has AM or PM, also in French, Spanish and Portuguese
- New tests check every language's placeholders, `&`, line breaks and that each shipped `.mo` matches its `.po`

**Update details**

- A development build's release notes now list what has changed since the last stable release, so the update window shows something for the Dev channel
- An update that is refused says why in plain words, without "UpdateError:" in front
- The message after an update that could not be repaired names the Uncle Farmer folder, and says what to do when bootstrap.exe is missing or too old
- Downloads and GitHub's answers have a size limit, a download whose size differs from what GitHub lists is refused, and the changelog has an overall time limit, so "Update now" is never greyed out for long
- Routes: the walk-cutting search never loops on a reach or stride under 1

**Updates: a declined update, a damaged rescue copy, and what you are told**

- An update you decline, or leave unapplied when you close Uncle Farmer, no longer looks like an interrupted one: no "the update didn't finish" message at the next start, the downloaded files can be cleaned, and a newer build offered in the same session downloads
- A rescue copy in `.recovery\runtime` that no longer matches (an antivirus took a file, the manifest is lost) is built again from the running copy at the next download, instead of refusing every update; the old one stays until the new one is complete
- The update is checked before Mist World is closed for it: a disk that is not NTFS, too little room, an update that must be recovered first and another update under way are said first. The question now says that a game that does not close within 20 seconds is ended
- Starting Uncle Farmer while an update is being downloaded or installed says so and closes, instead of doing nothing. When the update is the open Uncle Farmer's own download, its window is brought forward first. A self-test (`--self-test`) is no longer stopped by a download or an unpacking, only by the copier replacing files
- The check before an update no longer freezes the window while it reads the installation, and it leaves your own folders (logs, results, profiles...) alone: a link or a big results folder there no longer refuses the update, since the rescue copy takes none of it
- Starting a second Uncle Farmer when Windows won't give the open window the focus: the window is restored and its taskbar button flashes, without a message box that a screen reader would announce as an error
- When the agent file is missing from Uncle Farmer's agent folder and the game's settings don't load it, you are told at the start and what to do, instead of only a line in the start log
- When `bootstrap.exe` could not restart Uncle Farmer after an update, the note it leaves is now read and said at the next start. When an update was interrupted and the recovery copy it needs is missing, Uncle Farmer says so at once, unless the update never reached the installation (a download or an unpacking cut short): then Uncle Farmer settles it itself and starts. A rollback that could not finish shows a message box
- A stable release is now verified and its exe self-tested before it is published, as a CI build is
- The update address given by GitHub must be an https link to GitHub, or no update is offered

**Kill counting: area skills that hit many monsters**

- Kills made with an area skill that hit more than 16 monsters were not all counted, and a pet's or another player's area skill showed only its first 16 targets; the agent now passes on up to 128 result rows and 128 struck targets per cast (part of agent version 88, restart the game to load it; an agent 87 still counts only 16 per cast).

**Agent: stricter connections, fewer silent failures (agent version 88, restart the game to load it)**

- With an older agent (87) none of what follows is in the game: connections are not bounded, failed commands are logged with their text, the chat queue is not capped, and the other repairs below are missing. Agent 87 only adds what the menu choice needs.

- The agent no longer lets a program that connects without logging in cost the game a thread and its memory: an unauthenticated connection has 10 seconds and a 256-byte first line, there are at most 64 connections at a time, and a command line over 1 MB ends the connection. A connection refused for a missing thread no longer leaves its socket open.
- A failed command is logged by its verb and kind of error only, never with the text of a message or a number the player typed.
- `sounds`, `menus`, `casts`, `wear`, `report` and `said` answer "bad number in" for a number that is none, like the other commands. A reply holding a line break from the game's own text stays one line.
- The chat queue holds at most 50 lines: a loop that sends faster than the game allows is told "the chat queue is full" instead of queuing lines that leave minutes later.
- A Shard Broker sale is sent for the NPC whose menu is open, not for whoever is selected. A menu text is translated from the first read once the game is known, even when a sale was the first command.
- The points, rage and pet shown for a character are no longer those of the character before after a switch; a character sheet that can't be read in full leaves the last good one in place.
- Left Ctrl let go while a text box opens is let go (it used to stay held until the next key); two connections pressing and releasing the same key can no longer cross.
- A text box command stops waiting for a frozen game after 8 seconds. A voice recording that does not stop keeps the microphone line: a second one is not opened beside it; the sound files of played voice messages are removed after an hour.
- The agent writes why it failed when one of its start-up pieces throws, and the next ones still start; a login that fails says so instead of staying "logging in" (and one that was passed by a newer login says nothing of it).
- `build_agent.py` builds the jar beside the old one and replaces it in one step, and stops when a game has it open.

**The agent: held modifier keys and a game left silent**

- The player's Shift, Ctrl or Alt held when a bot run starts (or resumes after a pause) no longer stays "held" in the game, which turned every key of the bot into a combination; and a refused key guard no longer leaves the run count high.
- A game left silent by an Uncle Farmer that crashed or was closed by force talks again the next time Uncle Farmer starts, unless its speech mode keeps it quiet or you muted it by hand.

**Smaller fixes: prices, renames, the market list, the import and the chain**

- Potion Maker: starting with the market among the places to take materials from, it names the materials the plan needs that have no most price and asks first (it used to ask only when no material had any price, and also when nothing was to be bought).
- Saving a plan or a script under a new name tells you what still uses the old name (schedules, the character chain, the Before and After farming lists, an Autopilot day). Nothing is changed or blocked.
- Several market windows share My list and the seller IDs: a window opened earlier no longer puts back an item you took off in another, or loses one you added there.
- The question before importing character settings says everything it replaces (the team, the talents, the medals, the Before and After farming lists, the Autopilot) and what it keeps (scan, hearthstone place, gathering places, account, the Autopilot's daily schedule).
- A run that muted the game gives its speech back according to the mode you have when it ends: Always keeps the game muted, While a bot runs gives it back.
- Stop ends the character chain's log-out at once, as it does for the transfer; reinstalling the agent at start-up waits for a chain or a transfer between two runs.

**The agent installer: clearer refusals, safer closing, a real check of the agent file**

- The agent installer is more careful with the game's options file: it says at once, with the file's name, when it is read-only or open elsewhere, shows the real state again after a refusal, leaves a UTF-16 file alone (and rewrites one a power cut filled with zeros), refuses a folder without mw.exe, keeps the game folder after Install then Cancel, clears old temporary files beside it, and an unreadable options file no longer stops Settings from opening.
- Closing the games for a reinstall checks again which processes are games, answers even if the closing fails, and asks several games for their agent version at once.
- Find the running game offers the game that already has the agent; the process list is no longer cut at 4096 entries or 1024-character paths.
- The Sound Silencer says when the saved muted sounds can't be applied to a game; the build self-test now checks that the game agent is a real jar.

**The agent line: no line to a missing file, the right games, and errors you can hear**

- Install refuses to add the agent to Mist World's settings when the agent file is missing from Uncle Farmer's agent folder (the game's Java won't start with a line that points at nothing); the button is greyed out and, at start, Uncle Farmer offers to remove such a line instead of offering a reinstall that can only fail.
- The reinstall at start and Install in Settings close only the Mist World windows running from the game folder in Settings; a game of another copy of Mist World stays open and no longer brings the question back at every start. The questions say that a game that can't be asked to close itself is ended at once.
- The agent line is recognised whatever the letter case, the slashes, a trailing slash or the short (8.3) form of the folder, so it no longer reads as "another Uncle Farmer's agent".
- Install and Remove keep the other settings of the game's options file byte for byte, including ones saved in the Windows code page.
- Uncle Farmer in a folder whose name has square brackets finds its games, its routing library and its report files.
- A second launch that can't bring the open window forward says so (Alt+Tab or the taskbar), and no longer takes a folder of the Explorer called "Uncle Farmer" for the open window; a start that fails says so in a message with the log to read.

**Scripts, private messages and windows: smaller corrections**

- The script check now refuses, before anything runs: a negative or fractional `repeat`, `kills=`, wait, hold time,
  key time or cell; a `hold` of more than a day; a key name the game has no key for (`key banana`) and a `hold` of
  a combination; a `login` anywhere but the first line, inside a block included; two `sub` blocks of one name; a
  `set` of `true` or `false`; and a name nothing gives a value (`HP_PCT`, a typing mistake). `buy 0`,
  `sell Milkfish 0` and the like now do nothing and say so instead of walking to a shop.
- A name with an apostrophe (`talk Mary's Shop`, `use Dragon's Blood`) needs no quotes, even when a line has
  several of them, and a `#` comment after one is cut off. `survey Cities` and `farm patrol=Random` take any case;
  a wrong `farm map=` names the map. A recursion message names the sub that really calls itself. Superscript digits
  in `keep_drop`, `keep_level` or `market` are an error, not a crash. A `monsters` or `drop_left` read twice in one
  condition is read once.
- Private messages: a wait with no run no longer holds the message thread: `status` is answered, other commands are
  answered "Busy" and `stop` ends the wait. An error is no longer sent as Python wrote it. `start x` asks for the
  whole name when several plans fit instead of starting the first. `quit game` waits (up to 20 seconds) for the
  stopped run to write its end before closing the game. The help lists every command.
- Pause or go on (F6) logs a character back in while a message wait has it logged out. Closing with an update
  waiting says why nothing closes; Check for updates says it is looking; Scan now and the tools say they are
  reading the game. A log line with a double space in it is read whole. A game that did not hear the voice, keys or
  "always mute" setting is told again (a few times), whichever way the setting was changed.
- Character window: Save no longer resets the respawn rule or a potion key typed by hand; Copy from another
  character changes neither list when the second one can't be read; Advanced refuses an empty key the bot always
  presses; the heal skill box no longer says "half HP".

**Script check, the character chain's logout, and the private-message queue**

- Script check: `restock`, `sell_shards`, `clean_bag`, `update_shard_prices`, `store_items`, `heal`, `hearthstone`,
  `manage_team`, `break`, `on_stop`, `end` and `else` now refuse any word after them. A line like `clean_bag check`
  used to pass the check and then throw things away for real.
- Stop now also stops the logout the character chain is doing between two characters.
- The private-message answers queue is guarded against other threads adding to it while the messenger reads it,
  which could drop the messenger thread and lose the waiting answers.

**Sound Silencer keys, and a game that is slow to answer Ctrl+M and Ctrl+U**

- Sound Silencer: Enter in a list moves the selected sound to the other list, F2 renames it and Delete removes it.
  The main window now says when the sound settings were saved and applied. When the game's sound files cannot
  be read, the sounds already in the lists can still be moved, renamed, removed and saved.
- Ctrl+M and Ctrl+U no longer hold the window while a game is slow to answer, and say "No game answered. Try
  again in a moment." for a game that did not answer instead of "No game with the agent is running."
- A sound ID list with a very long run of digits is refused with the usual message instead of Python's own;
  a refused request in the run's sound listening no longer spoils the next ones; the NVDA speech DLL is
  loaded once even when two threads speak at the same time; the games' speech state is forgotten when the
  last game closes instead of being looked at four times a second.
- The script help now says that sound_mute replaces the Sound Silencer's list.

**Game speech and the Sound Silencer: a game that missed a command**

- A game that did not answer the "mute its speech" command (still starting, or its sound not loaded yet) is now
  asked again every few seconds, in "Always" and "Whenever its window isn't in front", and when "Always" ends;
  Ctrl+M and Ctrl+U say that the game's sound isn't ready instead of calling the agent old, and a bot started in
  such a game says it could not turn the speech off. The voice-fix and other-programs'-keys switches are also
  sent again to a game that missed them.
- A game whose sound is only not loaded yet is asked again at every look, however long it takes; one that never
  answers is left alone for a minute after five tries in a row, then asked again. The count of failed tries is
  forgotten when a game closes, so a new game that gets the same process number is told from a clean start.
- A private message's `wait` with no run uses its own connection to the game (closed when the wait ends, however
  it ends), so the log-out and log-in no longer queue behind the message reading.
- Pausing a bot no longer gives a game its speech back, then mutes it again, when its speech follows the window
  in front.
- The Sound Silencer no longer shows an empty list when the saved one can't be read or isn't valid: it says why,
  aloud too, and keeps Add and Save off so the saved list is not written over. The restore of the saved rules no
  longer unmutes a game when settings.json is busy for a moment: it tries again.
- A new game that gets the process id of a closed one is silenced and set up like any other.

**Menus and shops: smaller fixes**

- A menu that closes while the bot walks its cursor to an entry stops the key presses instead of pressing on, and
  a team invite that comes up over a menu is declined instead of being answered with the menu's own "yes".
- The "no menu entry like ..." message (and a script's `choose` failure) says the entry's words, not the
  pattern's backslashes and brackets, and closing dialogs now reports in the log when one stays open.
- A Shard Market plan the agent may have half sent is settled by the bag instead of being sold again from the
  start, and an unconfirmed sale says that the rest of the shards isn't tried yet.
- A shop whose quantity box took no order is followed by the next nearest shop when nothing arrived in the bag.
- The NPC survey: a broken or Notepad-saved (byte order mark) survey file no longer stops the whole survey (a
  broken one is kept as .corrupt and the map begun again), the game's text lists are read again once the game
  folder is known, and repeated entries of the same text are opened once.

**Menus and transactions: counts you can trust**

- A sale, a purchase, a storehouse deposit or a chest no longer counts the wrong thing when the game answers a bag
  request with an error: nothing is counted for what could not be checked, instead of reading the error as an
  empty bag (ten potions "sold" that were never checked, or a whole bag "given" by a chest).
- Sales, purchases and deposits now count from the bag once the character is at the NPC: what was drunk, picked up
  or earned on the way no longer shows up as sold, stored, bought or as the sale's arnebia.
- Two NPCs with one name (the airship administrators of a city): when the one asked for is out of sight, the bot
  no longer talks to the other one while looking around.
- A storehouse that does not open its second menu is asked again (three times in all), and says so if it never
  comes, instead of saying the menu has no such entry.
- The "how many" box is closed again when the game did not take the number, so it no longer swallows the keys
  that follow.
- The NPC survey no longer marks an NPC as read when the character died or the game was lost while reading its
  menus.

**Smaller fixes in the map and data files**

- The map model cache really keeps the most recently used maps, and a blank line in the map geometry file no
  longer stops every map from loading.
- A digit that is not a plain number (a superscript, say) is no longer taken as a map or table number, and no
  longer raises an error in a learned landings file, a transport's count or the seller cache.
- A travel map whose arrivals can't be worked out is tried again instead of being left half done, and the open
  world is worked out again after a learned landing.
- A broken market list from the server falls back to the shipped list, and a malformed entry in the learned
  dungeon entrances is ignored instead of raising an error.
- The scripting guide no longer says the quick patrol loop is always the shorter one.

**Learned files, shipped data and map names**

- What the bot learns on your PC (the shops it has seen, the places a teleport skill reaches, the bonus of
  medals that share a name, the experience a level asks for, where guards stand) is no longer lost when
  another program holds the file for a moment or a power cut leaves it half written: such a file is left
  alone, or kept as .corrupt before it is started again, and every note is saved all at once.
- After an update brings its own shard price list, the Before and After farming lists read the prices again
  from the Shard Broker instead of trusting a reading made before the update for up to 8 hours.
- Map names that have brackets of their own ("Tiger Mountain (tutor and pupil)", the gang maps) are understood
  by scripts. A map name that several maps share is said so by end_at, survey and farm map=, as travel
  already did.
- map=best never picks the game's test map; where no field is known for the level it says "no farming map fits
  level N".
- A damaged data file now gives one answer: the atlas and the knowledge file stop with a message that names the
  file, every other one is left out with a line in the log; a file saved with a byte order mark is read by all
  of them.
- The short patrol of the Volcanic cave is built again to keep off the lava. Only the short loop is fixed: the full and quick loops of that map (5242) still have points on lava, which are moved to the nearest walkable cell, the longer tour included.

**Results and kill counting**

- Map by map now adds up to the run's total: what a map made before the character leaves it (a trip, the end
  of a wait on another map, the start of a farm) is counted for that map, and so is a death that sent the
  character to town.
- The Results window and the `today` private-message command no longer count a run twice during the moment
  its records are saved; a run is saved once even if two things ask at the same time.
- The kill made in the last moment before a pause is counted, and so is a fight that comes before the run's
  first look at the game. Pausing no longer skips counting the pause when reading the last kill fails.
- "Last run" shows a run carried on after an interruption whole, as the end-of-run summary does.
- A run that only gained battlefield merit, opened chests or gained a level is kept in the history.
- A damaged line in a results file (a text, an empty value or a wrong kind of table where a number or a
  number-filled table should be, in the run's totals or in its damage block) costs only that line, not the
  whole window.
- Long fights on one monster by other players keep only their last 10 seconds for the kill-rate estimate; the
  field log no longer writes a monster's cast twice when the map changes.

**Smaller fixes in the foundations**

- A log size or file count in settings.json that is not a usable number (an integer of hundreds of digits,
  say) no longer stops Uncle Farmer from starting or the Settings window from opening: it counts as the
  default.
- The field log writes valid JSON (a NaN becomes null), and a note in it that cannot be written is dropped
  instead of raising into a fight, whatever the reason.
- A trusted-players entry made of digits such as "²", and a time such as "²:30" in a schedule, are handled
  (a name, and the usual "write it as hours:minutes" message) instead of a raw Python error.
- The farming day's reset and the default stop time follow a summer-time change that falls before the reset.
- Moving a file over another one the app holds open, the self-test report in a folder that doesn't exist yet
  (or that cannot be written: exit code 2), and a line break in a request to the game's agent (which shifted
  every later answer) are handled.
- A lost connection while asking the game for HP, MP or the character sheet now stops the run with its reason
  instead of being taken for "the agent can't".
- With skills pressed by keys, the wait between two attack keys knows every attack key of the game.
- Failures the bot carries on from are noted once each in the day's log ("carried on after ... failed"), so a
  report shows them. The guide now says the logs of past days are not deleted.

**The end of a run, the log and the report**

- The end of a run (results, closing the link, telling the window) now always happens, even when a step of the
  After farming list or its log line fails.
- A log line or crash trace holding a lone surrogate character is written escaped instead of raising.
- The report hides the whole Windows user name when it holds a space or an apostrophe, up to six words, and
  when it ends a quoted path.
- The report dialog, the zip's README and the user guide now say what the report holds (character names,
  trusted players, saved replies, profiles, plans, scripts, settings).
- A character profile that cannot be saved (a locked or full disk) no longer ends the run as a lost game and
  restarts it: it is noted in the log and the run goes on. Any other file error that ends a run leaves its
  traceback in errors.log.

**Game reading, part two: smaller fixes**

- A game that answers with something that is not a reading no longer breaks the Games list, a port file that
  disappears while it is read no longer fails the search for games, and a language file the game rewrites (or
  one an antivirus held while it was read) is read again instead of staying as it was until the bot restarts.
  A `lang.txt` that cannot be read for a moment is no longer taken for English. A file that stays unreadable
  is tried three times, not every 30 seconds for ever.
- The hourly timing line says "no kills" instead of a time per kill when there was none.
- A quiet corner with only town NPCs and loot on the ground is no longer taken for a frozen game; a pause
  whose position could not be read makes the walk plan again; the map is never handed on as 0 after a change.
- Items with a number in their name (enhancement and skill crystals, experience acceleration cards including
  the 1.5x and 1.75x ones) are found in the item table, and a "Level 40 upgrade gift bag" is no longer offered
  to the shard market. In scripts, `mp` and `mp_pct` are -1 when the last MP reading is more than two minutes
  old.
- The game's memory check says once in the log when it cannot be read, and tries again every minute; the list
  of learned numbers is saved off the thread that reads the game.

**Game reading, part one: the bag, other languages and menus**

- Reading the bag no longer says "there's no <item> in the bag" when the game merely failed to answer: the bot
  tries the arrow keys instead, and where it cannot read the bag at all it says so.
- With the game in another language, a name the language pack leaves as it is (such as "Arnebia" or "Garnet")
  no longer comes back with a space in front, which stopped some shards from finding their price.
- With the game in another language, shop and Shard Market rows read by index are now matched by their
  English names, as with the English game.

**NVDA: Alt letters, answers to your keys, and where an error leads**

- Alt letters that two controls of one page shared (so one was out of reach) are now one each, in every
  language: Fighting, Travel, Daily chores, Autopilot, Gem Breaker, Dungeons, Gathering, Private messages,
  chat filters, Contact, the Sound Silencer, the schedules, the market, the chat, the popup menus, the Games
  list and the Tools, Run and Help menus. A test goes through every window in every language. On the
  Fighting page two boxes (fighting monsters another player is already killing, and stopping when broken
  gear can't be repaired) have no Alt letter any more: there are more boxes than letters.
- A key for a menu entry that is greyed out (Tools, Character, Run) says "can't be used now", as the keys
  that work from anywhere do.
- "Speak important events with NVDA" unticked no longer silences the answers to what you do yourself
  ("Paused", "Stopping", "Select a game first"): only what a bot or a job reports on its own (the chain, the
  transfer, a game lost, a schedule that starts, a chain or a transfer that stops by itself, a run that can't
  carry on, the schedules' file that can't be saved).
- Muting or unmuting a game says its name as the Games list shows it, not an internal key.
- In the Before and After farming lists, Enter edits the selected action and Delete removes it.
- A refusal when saving (a talent list to fill, a team name, a key, a time, a number, a farming plan's time,
  item, name or spot) takes you to its tab and its field before it is read out.

**Smaller game fixes: routes, voice, sounds and caves**

- Walk to: the White Bone Cave is in the list of dungeon entrances, and `go dungeon White Bone Cave` finds it.
- Walk to, Show the route: the route is planned with the Travel settings of the character you are logged in
  as (rides and airships, VIP, walking first, the level a ride needs, the hearthstone's name), so it is the
  route the walk will take. It says under the route that it does not count your bag or your class's teleport
  skill. A VIP ride no longer shows an Arnebia fare. It also says that a ride the game turns you away from
  is only found out on the trip.
- The trips to the nearest NPC (shops, bank, storehouse) are planned the same way: "Walk whenever the maps
  connect on foot", the rides your level or an earlier refusal leaves out, VIP fares and the stones box now
  count when the nearest one is chosen.
- A hearthstone with a custom name (Hearthstone item in Travel) is now planned, pressed and learned by that
  name in the route, not only in the "go home" step. The setting's text and the guide now say that the
  hearthstone stays the last way out of a blocked walk even when the stones box is unticked.
- Speak the results: a character that only ran tools hears its last tool run, not "No results yet.".
  Scan now says when the scan failed, instead of "scanned".
- The game's own voice: a game muted by Always talks again when you choose another mode (a running bot still
  keeps it quiet until it ends), and Always mutes it again later. A `mute` or `unmute` sent by message is your
  choice, and the end of a run no longer undoes it.
- Sound Silencer: choosing Save, or pressing Enter to add an ID, before the available sounds are read says it
  is still reading, instead of calling the sounds unavailable; a damaged sound index no longer leaves it
  reading for good. The guide says that a script's `sound_mute` replaces the whole list, saved rules included.

**Plans, schedules and Autopilot: fewer silent changes**

- Autopilot: a keyboard profile step in the Before or After farming list made the script of the day invalid
  (it could not start), and the window refused to edit or add one with a false "no longer exists". The script
  now writes it as the `keyboard_profile` command and the lists offer the profiles, as in Character settings.
  A script of the day written by an older version with such a step is put right when the day starts (the
  step line becomes the command); the rest of the script is left as you have it.
- Edit schedule: the script of the day made by the Autopilot window is found whatever dots or long dashes the
  character's name has (it was marked "no longer exists"). A script file you put in the scripts folder yourself
  with a dot in its name ("ma.v2.mwf") keeps its own name in the lists, in the last run and in the schedules.
- Switch account: when another character comes into the selected game, the plan it ran last is proposed,
  not the previous character's. A choice you made before logging in is left alone.
- Edit schedule: a schedule whose plan or script was deleted, or whose character is not known any more,
  keeps them (the plan or script marked as no longer existing) instead of silently taking the first one; an
  older schedule that names its character plainly gets that character; Save with no known character says so.
- Farming spot editor: a spot on a map without monster zones keeps its map when reopened, and "Area around me"
  works only on the spot's own map, like the point and circle buttons.

**Stops and ends that did too much, or not enough**

- The computer's shutdown now waits for a character chain, an arnebia transfer or a lost game being
  opened again, not only for running bots. Stop and Stop every bot cancel a shutdown that is waiting,
  and so does a setting changed meanwhile. A shutdown that waited for a chain is no longer held back
  by a schedules file that can't be written.
- A character stopped for safety (too many deaths, no potions, broken gear) is no longer sent back
  to farm by the character chain when it still had drop time left. A plan that ended early on its own
  time or kill limit, on "stop before the next level", or because every farm of its script was already
  done, still is.
- Stop pressed during the After farming list no longer counts as the end of farming: the game is not
  closed, and a computer shutdown you cancelled is not armed again.
- "Stop so I can take over" (HP stays low) really stops where the character is: no walk to the end
  place, no After farming list, no closing the game or shutting down; a chain ends there. The chain's
  help no longer lists it among the safety stops that mark a character as done.
- A run carried on keeps "back to start" at where it first started, not where it was carried on.
- A game lost, or Uncle Farmer closed, in the middle of the After farming list is opened again and
  carries on with the steps that were left; the game isn't closed nor the computer shut down meanwhile.
- A schedule that falls between two characters of a chain waits instead of being lost, and Stop every
  bot drops the schedules that are waiting. Stop every bot can be used while only a schedule is
  waiting for its game.

**Small fixes in the key window, Settings and the arnebia transfer**

- Change key: a key that may stay unset (the hearthstone hotkey, the character sheet key...) can be
  emptied again: clear the name and press OK. The keys the bot always presses (discard, choose in a
  dialog, close a dialog, action menu, teleport to the team leader: it was shown as none and Shift+P was
  pressed all the same) can't be emptied. Pressing Shift (for Shift+Tab) or Ctrl on the
  way to a key no longer saves "shift" or "lctrl"; they count only when pressed alone and let go.
- Settings: Install and Remove of the agent wait until no bot, character chain, transfer or lost run
  waiting to carry on is running, as the reinstall at start does. Remove now says it is done at once
  (Cancel doesn't bring it back).
- Arnebia transfer: "the half of ... never started" names the character instead of "give" or "take",
  and Stop ends the log-out between two halves at once instead of letting it finish.

**Results and the chain's files survive a crash**

- The results of a run killed before a character was signed in are recovered at the next start into the
  "unnamed" results, where a normal end would have put them, instead of staying in the folder for good.
- A run's results were only written when it ended, so a crash, a power cut or a slow close lost them.
  While it runs, what it has earned is now kept every couple of minutes beside the results, and the next
  start adds it to the character's results.
- The character chain's list and its marks for the day are written whole or not at all, and read again
  when another program holds them for a moment, instead of being taken for an empty chain.

**Deleting a plan, a script or a keyboard profile says who still uses it**

- The question now lists the schedules, the character chain, the Autopilot day and the Before and After
  farming lists (and scripts, for a keyboard profile) that still name it, and answers No unless you
  choose Yes. Nothing else is changed.
- A character's Autopilot day set to one script of the day no longer farms the best map when its plan is
  gone and the script isn't written yet: it has nothing to run, as with the Triggers lists.

**Bag, market and craft windows: fewer silent losses**

- Bag and supplies: an unticked supply line you made is now kept (only a suggestion nobody ticked or
  changed is left out); copying Supplies no longer counts such a suggestion as "already there"; Add a
  supply for an item already in the list selects that line instead of making a second one; Add an item
  says where the item went. Two lines of one item no longer buy it twice during a farm.
- Market searcher and buyer: Check only follows the spending limit as the real purchase does; a buy or a
  check lists what became of each lot; the status names the category a search was limited to; **Delete from
  my list** takes an item off My list; **Stop** ends only a market job, never a farm.
- Craft equipment: a price typed in the box counts without pressing **Set that price** (also when you
  choose another material), and starting to buy with some material left without a price names those
  materials and asks first.
- Buy collection items: reaching the 30-page limit of a run is no longer reported as the end of the list.

**Team, gathering and construction report fixes**

- A follower set to "Heal only" now reads its skills when it starts following (also for a `follow` sent by private
  message), so it heals the team at once and no longer says it has no team heal.
- Gathering: a place you chose or added that the game refuses is no longer tried again and again; it is tried once per
  run, then the others are used (also when the refused place is a known one), and the gathering ends with a clear
  message when none is left.
- The Team tab (who may join, who gets the team) now understands `name@server` entries, like the Private messages list.
- A team invite from a trusted player is accepted during a run only when "Accept their team invites" is ticked, as
  when no bot runs.
- The construction report is published only by the character that read it (the window says so and greys out Publish
  otherwise; a script's `publish=` stops with a message).

**Profiles: typed keys, imports and the Autopilot window**

- A key typed by hand on Advanced's Keys tab, and the attack keys, are no longer overwritten by the next scan (at
  login, every 30 minutes, at the start of a run, Scan now). "Read keys from the game" gives the keys back to the
  game, and a typed key follows the game again once the game has the same key.
- Importing character settings accepts only a character-settings file (an export or a saved profile): the
  application's settings or a plan used to be taken in and reset the character. A plain JSON file made by hand
  is taken only when it holds the character's identity, its attack keys or its PK mode; one with only a few
  settings (say, the HP potion and the bag rules) is refused, and the message says why: an import replaces the
  whole profile, so the others would go back to their defaults. To share a few settings, share the whole saved
  profile or an export.
- Importing one character into another no longer carries the source's daily Autopilot schedule or its internal
  identity: the schedule could be taken over or deleted, and an old name-only profile could be listed twice. A
  schedule that belongs to another character is left alone by the Autopilot window.
- The Autopilot window saves only its own choices: what a scan or a run saved while it was open is no longer put back.
- Advanced keeps the pet settings typed on the character window, and Scan now keeps the mount, battle beast and
  potion choices not saved yet.
- A profile saved with a byte order mark (Notepad) is listed under its character's name and found by its id, and an
  emptied value (null) in no_damage_timeout, sheet_every or bag_full_at is the default again instead of stopping
  the window and the run.
- The script of the day is found by schedules, the character chain and "carry on" whatever the displayed name of the
  character holds (a dot, or the long dash of the Portuguese display).

**Broken gear, kept gear and resting**

- "Stop if broken gear can't be repaired" now also stops when a toolbox is in the bag but cannot repair the gear
  (turned down by the game, or a piece is still broken afterwards), and a stop that came due during a fight no longer
  waits ten minutes after it.
- Equipment thrown away after farming: once 30 pieces with a bonus were kept, the pieces behind them were never looked
  at and nothing more was thrown. A kept piece no longer counts against the 30: a pass goes past the kept pieces
  (remembered, so they cost no new question), asks about at most 30 pieces it has not asked about yet, and throws
  at most 30 pieces without a bonus. What is left waits for the next pass.
- A "Rest until HP" lower than "Rest before the next fight below HP" no longer sends the character round the farm
  loop without fighting: it rests up to the higher of the two marks, and the heal skill follows the same mark.

**Fighting settings are followed more faithfully**

- Unticking "Choose skills from what the game says" now makes the attack keys go in turn, even while empty
  skill keys are being filled, after a teleport skill is put on a key or used for a trip, after the Keyboard
  manager applies a profile, and after the XP loser.
- "PK mode: Leave as it is" no longer stops the target keys from being put back on enemies after talking to an NPC.
- An attack range of 5 typed by hand is kept instead of being read as "auto".
- The Assassin's own order no longer depends on "Use the combos of the activated talents", and the Elf is told when
  Pyroblast or Blazing Storm, set to "Whenever it's ready", can't be cast without the Blazing Combo talent.
- The dispel keeps working with "Use MP potions" unticked.
- An end on "the nearest map without monsters" chosen in a plan, script or tool is no longer cancelled by the
  Advanced box of the same name, which now only applies to the fallbacks (and says so).
- The dungeon setting for area skills is renamed to say it only concerns skills with no damage figure, and the
  guide says how deaths are counted.

**The daily stop is no longer lost**

- A stop time that came during a trip, a sale, the secret room or a Before farming step was noted
  as a failed step, and farming went on past the game's reset. The run now ends there.
- A private "home" or "come" received during such a step is no longer lost either.
- In the After farming list, a sale or a restock after a step that farms is no longer cut by the stop.

**Spending tools only spend on what was asked**

- Potion Maker: a recipe the spare arnebia couldn't pay for, or whose materials didn't fit in the bag,
  was not limited at all: its materials could be bought at the market with gold coins. They are no
  longer bought or taken from the storehouse. A recipe whose price page was missed is made only from
  what the bag already holds.
- A script's `market buy item=` bought any item whose name held those words, at any price when `max=`
  was left out. It now takes the whole name only and needs `max=`. With no `item=` it takes no other
  word than `check`. When nothing fits, it says whether no lot has that exact name at that price.
- Equipment Enhancer: with two pieces of one name, it could enhance the spare in the bag instead of the
  one worn. It now follows the worn piece itself, waits for a slow menu as your other tools do, and
  says when two pieces of one name leave it no way to tell which one you mean.

**XP loser: its settings stay out of your profile, and "lose" is counted once**

- A save of the character's profile while the XP loser ran (the hearthstone's home, for one) wrote its
  own settings for dying (no fighting back, no potions, no stop) into the file. They are now kept out of
  any save and put back when it ends.
- **Lose experience** had one number for all its modes, so "at least 30000" turned into "lose 30000" when
  the mode was changed. Each mode now keeps its own.
- "Lose N" in a Before farming list or a script, carried on after the game was lost, lost N again. What
  was already lost now counts, also when Uncle Farmer was closed meanwhile.
- The number typed for the mode you leave is saved too.

**Deaths and Start**

- **Deaths before stopping** now ends the farm at that death, as the XP loser does: with 3, the third death
  stops the run (the farm used to allow three and stop at the fourth). A profile set to 3 stops one death sooner.
- Start (F5, and the Run menu) on the Plans tab starts the plan or script highlighted there, not the one chosen
  on the Bot tab. The Start button on the Bot tab and F5 from any other tab are as before.

**Potions: when the one in use runs out**

- A red or blue potion chosen by name, once used up, left the character drinking nothing, and the run
  did not stop while another potion of that colour was in the bag. Running out of the chosen potion now
  stops the run, or brings a restock trip. A key typed in an old profile that has nothing left on it,
  with the potion left on automatic, drinks the best other one of its kind (said once).
- A ticked or unticked supply row naming a potion switched off **Stop when the potions run out** for that
  colour. Only a row that can still bring potions on this run (not in a dungeon, not when following)
  holds the stop back now.

**Ends that did too much**

- Secret room: a character the game gives an id is read where its shares are written. It no longer
  goes back every half hour once they are made, and says how many were made.
- **Hand the team over** and **stay in town** follow farming runs only: a tool from the Tools menu
  (Dungeons included) or a market job no longer gives the team away or stays in town.
- **Check only** ends where it read: it no longer goes back to where it started (so no hearthstone
  is spent for that), and never farms the dungeon the character is in. If its own walk left the
  character among monsters, it still goes on to the nearest map without them.

**Bag and supplies: Keep is saved**

- An item put in Keep was forgotten on Save, and a sale to a collection buyer (fish, ore, herbs) then
  sold it. The choice is now saved. **Put your Keep choices in again:** an item already shown in Keep is
  protected only once you have moved it out and back, added it by name, or copied a Keep list.
- Copying a Keep list from another character with "Replace" no longer removes a Keep choice of this one.

**Treasure chests: noticed sooner, and dropped sooner**

- A patrol walk went on past a chest that came into view, and read the game's chest lines only when it
  ended. It now stops for a chest it can go to, and hears an announcement or an opening on the way.
- Going back to a chest someone had opened meanwhile walked all the way there and searched. It now turns
  round as soon as the empty place is in view.

**A job or a start never acts as another character**

- Switching character in the game just as a tool or an automatic start began could run it on the new one,
  and a tool whose character had signed out could log them in again. The run now stops and says so. This
  holds for every tool, the game menu's included, and for private-message commands, `start` among them.
- A schedule saved with a plain name no longer picks the first of two logged-in characters of that name:
  it waits.

## 1.2.5

**Teleportation, equipment enhancement, and logs**

- Elf and Mage teleportation can open their destination menus with Space from the combat skills panel when the spell has no usable hotkey.
- Equipment Enhancer lists eligible unequipped gear.
- Character sessions, application startup and shutdown, and updater activity have separate log files.
- Outdoor movement replans around other players blocking the route.

**Walking: an NPC that shows up on the way is walked round**

- The game shows an NPC only from some way off, and a walk was planned round those in sight at the start:
  one met later was walked into (the same cell stuck three walks). The walk now checks the leg ahead for
  NPCs as it does for players, and plans again round them. An NPC standing in the only way doesn't stop it.

**An item on two rows: the storehouse, a sale and the bag**

- The same item restricted from trading and not is two rows. The bot asked the first row for all it
  needed, and the game gives nothing when that is more than the row holds: with 12 potions on the first
  row and 2,300 on the next, it took none and bought them. It now asks each row for at most what it
  holds, then goes on to the next one: taking out, storing, selling to a shop, throwing away and the workshops.

**Results: no more "null" read aloud**

- A line of the results with nothing to show (no critical hit, no defence break, no monster killed, no hit
  data) said "null". It now says "no hit" or "none", translated like the rest of the results.

**Healers: healed up in town after a flee, and their own heal before a teammate's**

- A Priest or a Sorceress that fled a lost fight drank one red potion in town and sat there: its red potions
  waited for 50% (its heal skill does the rest), and the game takes no skill in a town. Three such flees in half
  an hour ended the run as "this map is too hard". A healer now walks out of the safe zone, as an Elf does to cast
  a teleport, and heals there with its skill up to 90%; with no MP, attacked, or no way out near enough, its red
  potions heal as anyone's do, back in town. It doesn't walk out with monsters near, and goes back into town if
  attacked. In a city, a village or the strips by a map's exits (the game's own map table), the bot now knows no
  skill works: red potions aren't held back for a heal skill and no heal, buff or dispel is pressed between fights.
- Following a player, a healer whose own heal is due (under its "heal below" mark) heals a teammate first only
  when the teammate is worse off. A teammate whose HP never moves at all, in a fight too, is a reading the game
  doesn't refresh: after five such heals the teammate heals rest five minutes (a player's Priest healed a leader
  the game kept showing low, over and over, while its own HP went). The pet's heal follows the same rule.

**No more spinning on a monster shooting at us while someone else kills it**

- A monster attacking us from afar while another player (a teammate too) is about to kill it was picked, turned
  down on the way as "about to be killed by someone else", and picked again at once because it attacks us: the
  same monster about 16 times a second until it died, the character standing still under its shots (an
  Assassin's night: 713 times). The bot now leaves it as about to die and fights another one. One attacking us
  that nobody else is killing is always fought back, as before.
- A monster our pet is fighting is never left as "about to be killed by someone else" any more, even when
  another player strikes it too: the pet's hits make the kill ours. A run that stops by itself waits until
  nothing hits it any more, a monster about to die to someone else included.

**Gathering: the gang's areas used to the full, and nothing spent for nothing**

- A gang's production area is now left through its Teleportation circle ("Return to Main mansion"). Its Action
  menu has no "leave": with a full bag the bot waited there for the half hour to end, and the way to the buyer
  from inside failed.
- Vitality is looked at before paying for a gang's area and before setting out to gather outside: with none
  left the bot no longer walks there, pays the entry and hears "lack of vitality". With less than a half hour's
  worth (about 53 of 100) it says so and still goes in, but never pays an entry fee with under 10 left.
- In a gang's area a start that brings nothing is tried again every 30 seconds until the half hour ends, instead
  of walking out after three tries; the bag counts as full there only at its whole load (or "overweight"), not at
  the farm's "bag full" mark, which gave up the rest of the half hour bought.
- Outside, a start the bot itself missed (the bag's Profession skills panel not reached, its question not come)
  no longer marks the place as refusing us until the next rank.
- Whatever says no to a gang's area is read before anything is done for it, a sale first included: a fee found
  earlier today, a saturation found too low in the last two hours (it fills up again), a gang the Gang
  Entrance's lists didn't have in two runs today, a gang seen without the area on two days after both of its
  hall's entrances were looked at (looked at again after a week). Each area's level is kept from day to day, in
  the character's profile apart from its settings: a run no longer undoes what the player changed in Tools,
  Gathering meanwhile, nor the window what the run learnt (the places that refused us are kept the same way,
  moved there from the settings the next time they are saved). Neither goes with an exported profile.
  Settings that don't read as numbers (a file edited by hand) fall back to the defaults instead of stopping.
- New box, Tools, Gathering, Gangs: go to the highest-level area first (the list's order otherwise). A half hour
  takes about half the day's Vitality, so the first area is the one gathered in full.
- A character whose gathering settings were never saved now skips gang areas under 80% saturation (0% before);
  settings already saved keep their own minimum (0% for those saved before it existed).
- A run that starts inside a gang's area marks that gang's visit as done, by the area's name, and no longer walks
  to its entrance again afterwards. A member standing in their own gang's outer hall goes in by the entrance
  there, without the inner hall's guard. A stay in an area is never waited out for more than 45 minutes. Leaving
  a dungeon or an area, a slow "are you sure?" is waited for instead of being missed.
- Herb gatherers have places outside at last, shown by a player, each near a map's way in from a town: Abundant
  green hills (level 30), Valley of Luxuriant forests (60) and forest in the deep mountain (90). Fishers get the
  level-30 lake of beauty of river and mountain, by Giant rock City's side and by Tulip City's, and a second place
  on thousand miles of rivers. Miners get Lifting Platforms No. 2 and No. 3 and the underground mine (level 30), a place by
  each of its ways in (the three Lifting Platforms and Ancient Ruins); the Lifting Platforms have no level any more
  (any character mines there, as any fishes in central plains), Ancient Ruins is level 60 with a second place, and portal of the demon world (level 90) is new.
- Among places of the same level, the bot now goes to the one with the shortest trip from where it stands: by
  Tulip City's way in from Tulip City, by Giant rock City's from there (it always took the list's first).
- The Gangs page's shortcut keys are no longer doubled ("order" and "own gang" both took O), and seven Urdu
  messages about heals and caves are no longer written twice over.

**Skills that lay a burn are seen, and Ignition waits for five fire elements**

- Elf: Ignition now waits for five fire elements (three before). Measured on a farm, its burn after five
  elements took far more HP than after three, and Ignition brings no kill more either way: pressed less
  often, it spends less mana. It still goes right before Pyroblast or Blazing Storm.
- Every class: the fight now sees its own skills that lay a burn, a poison or a bleed. The game marks the
  hit that lays one, and the fight took every such cast report for a burn's tick and left it out, while the
  results counted it: 115 of an Elf's 127 Pyroblasts and every Blazing Storm, nearly every Corrosion Spell,
  Mind Whip and Slit Throat, half the Divine Fires, and the Fire Impact or Fireball after Ignition. The fight
  then never knew these skills' cooldowns, took the attack after Ignition for refused after a whole burst,
  and never counted a Pyroblast's critical hit for Blazing Combo. A marked report now counts as the cast
  when it answers a press of that skill made just before (its channel included); any other stays a tick.

**Each automatic action where it belongs**

- Stuck again and again, the bot no longer leaves the map by its exit or its hearthstone in a dungeon or a
  wedding hall (the day's visit was lost): there it only pushes and walks elsewhere on the map. In a town it no
  longer uses the hearthstone (it only lands in a town again); the town's exit still gets a trip going.
- Long buffs (a Hunter's auras, 2 minutes with a 5-minute cooldown) go up between fights only on the farm, at a
  dungeon's door, or following a player who asked for them. A tool at an NPC (a player's Hunter put up both auras
  while breaking gems), the end of every run, gathering, a script's talk or walk and town after a flight no
  longer spend them before the farm, nor does a town (a boss waited out there); any fight still puts them up.
- A chest hunt walks as a trip but on the farm map: its walk now stops for a boss coming, as a patrol does, and a
  lost fight may still flee.
- Private-message requests wait for the fight to end (a wait logged out, a come walked off between two attacks);
  a fight on the way inside another no longer leaves the outer one counted as over.
- With a menu of ours open, no skill is chosen at all: the page turned and a buff or a dispel was booked as tried
  though nothing was pressed, so the dispel could be taken for refused.
- Low HP with nothing striking and HP not falling (after a fight, back from a respawn) no longer spends an
  emergency shield or a big heal of minutes: potions and the quick heal do.
- The wait away from a boss runs the experience card the trip there paused. Running out of potions stops only a
  farm or a follower that fights (no longer a tool that stores or sells them; the warnings stay everywhere).
  The repair reads no sheet while a menu of ours is open and spends no toolbox while the experience loser dies
  on purpose. An item used by the arrow keys no longer browses a menu of ours.
- No corpse harvest in a timed experience dungeon (its minutes are its kills). A follower that fights keeps its
  pet out; one that only heals leaves it in.
- A farm that stops on its way (a death, a stop, a trip that fails) no longer leaves its own state set for the rest
  of the run; a survey, a follow's buffs-on and a dungeon held inside a trip put theirs back too.

**Gang bases: an ally's or another gang's told apart from ours**

- A run started in an ally's or another gang's outer hall (to craft, fish, mine or garden there) comes back to
  it by the gang's name at the Gang Entrance. It used to go through "Enter the Outer hall of the gang", which
  is always our own gang's, and then stop there ("led to ..., not ... - staying here"); back in our own base
  of the same style (two gangs may share one), it took that for the start. A character in no gang goes back
  by the name too.
- The bot knows which gang's base it stands in from the base's name ("Disorder Guild encampment": the map
  number is only the base's style, which two gangs may share) and learns the character's own gang. "My own
  gang's" in the crafting tools now means ours, not the ally's base we happen to stand in (arnebia went at the ally's
  rates); a named gang's base we already stand in isn't left and entered again; a way in that leads to
  another gang's base than the one asked for is said and not used.
- "Allied gangs" is looked at before "all gangs" (one short page against twenty gangs a page), and its rows
  ("GoldStars; level 5") are recognised: an ally was only ever found through the long list. Choosing a gang
  there goes straight into its outer hall; gathering no longer asks for an inner hall afterwards (only our
  own gang's can be entered).
- "No Entry" from another gang's Inner hall Guard is heard at once (it was a 5 s wait), and no guard is asked
  in a base known to be another gang's; "You have fed today" ends the wait for the feed's arnebia.
- A gang's production area dearer than the gathering limit is left for the rest of the day (70,000 and
  90,000 seen): later runs no longer walk there only to read the fee again. Raising the limit lifts it.
- "river gangster" (a dungeon) is no longer taken for a gang base because of its name.

**JSON through Python's own library: orjson is gone**

- Four advisories published in December 2026 (PYSEC-2026-4403 to 4406) cover every orjson release, with no
  fix. Uncle Farmer now reads and writes JSON with Python's standard library, through the same one module
  (jsonio): no native code of a third party left to patch, one dependency less. Measured on our data: the atlas
  (2 MB, read once at start) in 35 ms instead of 15, an agent's answer in 59 µs instead of 20 - nothing a run
  notices. Saved files keep their shape (one compact line, or two spaces a level) and their content (NaN
  is written null, as before: an older version would refuse a file holding NaN).
- The build still ships an `orjson` folder holding only a note: every release up to this one refuses an update
  without it.

**Sell the collection sells all of it**

- Sell the collection now (and a trigger, a schedule or a script's bare `sell_collection`) went only to the
  buyer for the character's gathering skill: a fisher's ore or herbs, bought at the market or got any other
  way, stayed in the bag. It now goes to that buyer first, then to the buyers for the other goods in the bag,
  and only to those with something to sell. Whatever the bag manager keeps is never sold, as before. Gathering
  still sells only what it gathers.

**Gem Breaker asks for what fits**

- When the Gem Craftsman refuses an amount (a bag too full for all it would leave), the amount that went is
  asked for again, not all that is left: a player's log showed 42 refusals for 14 breaks. After a sale for room
  the rest goes at once again.

**A planned restart, from the game's own chat lines**

- The game says a planned restart in the chat too, with no player's name (seen on a real one): its announcement
  an hour before, "The server will be restarted at 6:00 am UTC. Please do not perform important operations
  before restarting to avoid losing items." four minutes before, and "The server is about to shut down" seconds
  before the cut. The bot now takes the time from those lines as well as from the notices menu, every 10 seconds
  between fights (it was every minute, for the log only); a player copying them into Global changes nothing.
  "About to shut down" makes the coming cut a restart even with no time known.
- For the last 5 minutes, and until the server is back, no trip to town to restock, empty the bag or share
  arnebia (the farm goes on, the trip comes after), and a job that moves things or money - Tools, triggers,
  schedules, scripts: selling, buying, storing, restocking, crafting, breaking gems, gathering, the chores, the
  collection, the market's buy, the Arnebia transfer - waits where it is, fighting back, then goes on. Shard
  prices, losing experience, dungeons, bounties, the construction scan and Check only never wait. One whose
  restart doesn't come within 10 minutes of its time goes on anyway; a job under way is never cut; a run started
  just after a restart doesn't wait for it.
- A monster written off as "takes no damage" in the two minutes before the game's connection was found closed
  is fought again once the server is back: nothing took damage then (seen: a Flaming Wolf, seconds before the cut).

**A shield for a pack that hurts**

- Elf and Witcher: Magic Shield and Undying Resolve no longer go up just because three monsters strike at us:
  the pack must also have taken HP under 90% (or HP under 70%, as before, whatever the pack). On a night, three
  monsters hitting an Elf for 29-33 each (of 186,000 HP) sent Magic Shield up four times for nothing.

**The Assassin's profile, and a stun no longer taken for a stuck**

- Assassin: Fan of Knives goes only on two monsters or more, or a long fight. On one monster (142 of a night's
  161 casts) it hit 20% harder than Blade Strike for ten times the mana. Sap and Void Shift are never pressed
  while farming (left to the bot): Void Shift took the combos Piercing Shriek was saved for.
- Assassin: Shadow Steps and Shadow Cloak are cast with no cast report; their sounds (measured in game) now tell
  the bot they went off, read at once after a Shadow Steps on a walk. It was pressed again during its
  cooldown (19 of a night's 47 presses).
- Assassin: combos come back by themselves, about one a second (measured), and the bar was full in a quarter
  of a night's readings: Rapid Sting now goes whenever it is up with 3 combos or more (16 were kept before;
  tried in game, it hits about as hard with 3 as with 8), so Kidney Strike's critical window opens from 3 combos
  too (8 before: the bar would seldom get there), and Blade Fury Dance with the combos there are
  (the game takes it with fewer, tried in game: 14). Its own
  spend no longer cuts its own cooldown (Shadow of Erosion; not measured). Puncture still waits for 20: its
  debuff grows with the combos. Relentless Slash's +30% is counted for 4 s, as measured (it was 10), and the
  skill data no longer says it heals.
- Every class: on a walk, a monster's stun (the game's walking speed at 0, measured right after Scare, Sigh of
  Death or Pester) is no longer taken for a stuck: no step aside at random (45 in 45 minutes on a ghost map).
  Past 7 s in a row, a stop counts as before, and so does the next walk while the speed stays 0. A stun costs
  the walk none of its attempts, and windows are still closed during it. Each stun goes to the field log.
- Every class: when the walk to the pet's attacker stops for another monster in reach, that one is fought
  first; the pet rule no longer sends the bot back and forth between the two.
- Every class: in an emergency, a shield against magic damage only (Shadow Cloak) comes after the other shields
  and the big heals; under "defend below" it is not used.

**The Hunter's profile, and bosses watched during fights and walks**

- Hunter: Multi Shot and Rapid Arrows go only when they would hit two monsters or more, or on a long fight.
  On one monster they hit no harder than Arcane Shot and Aimed Shot for seven to eighteen times the mana
  (a week of a Hunter's nights: three casts in four on a single monster, over half of the attacks' mana).
- Hunter: Marked Shot and Burst Shot go only on marks the game showed after the last monster died (a mark
  dies with its monster: 24 of 64 Burst Shots hit nothing), weighed by how many marks there are. Their
  names now come from the Hunter's profile, and the reach past which the longer shot is worth it from the
  base attack on the keys.
- Hunter: Vine Trap goes down at our feet when a monster striking at us stands within it and HP is under
  80%. Concussive Shot, Throw Hunting Net and Tar Trap are never pressed while farming (left to the bot).
  Throw Hunting Net's range (15 yards) is in the skill data.
- Hunter: Vine Trap, Tar Trap, Bull's Eye and Turtle Guardian are cast with no cast report; their sounds
  (measured in game) now tell the bot they went off.
- Hunter: Escape jumps away from the selected target, and only with one selected (seen in game). The jump
  on a long walk is pressed only with a monster selected behind us, so that it lands on the way (it was
  pressed with nothing selected: 5,654 presses gave 424 jumps in a week); the jump away from a monster on
  top of us aims away from the target, not from where we face.
- Every class: a control skill the player set to Emergency (a trap, a stun) is used in an emergency; only
  shields and heals were.
- Every class: a monster striking at us or our pet from inside one of the map's elite or boss zones is
  fought, as from an elite's or a no-go circle (one Hunter died never shooting back); and the pet's
  attacker is judged by the farm's own rules, which ends a loop of hundreds of "fighting ..." lines.
- Every class: while farming, a boss within the steps kept from it now stops the fight under way or the
  patrol walk, and the bot walks off at once (it looked only between two fights); fighting back on a walk
  goes on as before. With no patrol spot clear of a boss near us, the boss is left behind for a while
  instead of walking anywhere. After a death in which a boss's hit was among the last ones (within 15 s),
  the bot waits in town before going back, as a wait away from a boss (a Hunter died six times in a night
  to the same boss); not when the game brings it back on that map itself. The field log says where the
  boss stood.

**Class profiles: the Elf and the Priest fight by their own rules, and silent skills are counted**

- Each class now has a profile: how close it fights, what the T key reads for it, its talent combos,
  and the bot's own rule for some of its skills. A rule applies only while a skill is left to the bot
  (Auto in the skill list); Never, Emergency and Whenever ready still win.
- Elf: Critical Blaze goes up in every fight when it is ready, not only in hard ones; Scorch in every
  fight too, while the global cooldown runs (it costs no attack); Lava Armor once a monster strikes at
  us; Magic Shield when struck and under 70% HP, or with 3 monsters striking (not yet seen in a game).
  Invisibility and Elven Ascension are never pressed while farming. Ignition is named when it is
  learned but on no key while Pyroblast or Blazing Storm is.
- Priest: Divine Fire and Mind Whip wait for a long fight (a monster with three times our HP, or a
  boss), unless the Divine Whip talent wants Mind Whip on every target. Concentrated Will goes up at
  the first strike, while the global cooldown runs; Soul of Redemption only under 25% HP. Spiral
  Blast and Divine Protection are never pressed while farming.
- Sorceress (Witcher): Corrosion Spell and Incessant Pain wait for a long fight, unless the Enhanced
  Explosion talent wants Corrosion Spell on every target; Summon Spirit goes up at the first strike,
  while the global cooldown runs; Undying Resolve when struck and under 70% HP, or with 3 monsters
  striking. Undead Grip, Break the Chain and Undead Ensnare (until its sound is measured) are never
  pressed while farming.
- Some skills are cast by the game without any cast report: the Elf's Scorch, Lava Armor, Magic Shield
  and Ignition, the Priest's Concentrated Will, Divine Protection and Soul of Redemption, the
  Sorceress's Summon Spirit, Undying Resolve, Break the Chain and her three totems. The sound the game
  plays for them on us (another player's, played where they stand, doesn't count) now tells the bot
  they went off: their cooldown is timed, the bot no longer presses them again for nothing, and the
  results count them. If the game's sounds can't be heard, the bot says so when it reads the skills
  and works as before.
- A boss counts as a long fight for every class, whatever its HP: its debuffs, damage over time and short
  fight buffs go on it, as on a monster with three times our HP.

**Results: a character's old file now really becomes its own**

- A character's results from before files were named with the server and number (Name.jsonl) were
  meant to move to its own file (Name--S1--41.jsonl) the first time it farms. The move never happened
  while Uncle Farmer runs, because it keeps its own data files open: the runs went on into the old file,
  and the Results window listed some characters with their server and some without. They move now.

**Potions: HP and MP asked for only at the start and in fights, if you wish**

- Character settings, Potions, Checking vitals: "Ask for HP, MP and the pet's vitals only at the start
  and in combat" (off by default). Ticked, the bot asks the game for our HP and MP at the start, while
  fighting, attacked or just hit. Between fights it asks only while a debuff waits for our dispel,
  while MP is below the blue potion's mark, and once after a support skill.
- For the pet, ticked: its HP and MP are asked for once when it comes out, in fights, when it was just
  hit, and while its MP is below its potion's mark. Its amiability is still read between fights, for
  its Rice Rolls.
- Nothing else waits for a fight. Our HP and the pet's are in the game's memory, so red potions, heals,
  resting, the low-HP stop, the pet's potions and Rice Rolls and the potion stock go on between fights
  as always. The character sheet is read as before.
- For everyone, ticked or not: once a support skill is cast between fights, and while a debuff is left
  that "Remove debuffs with the class's dispel" can try, HP and MP are asked for more often until a new
  reading comes. The dispel and the blue potion follow sooner. A character that uses no blue potions
  asks too while such a debuff is left, so its dispel works between fights.

## 1.2.4

**Safer shortcuts, cleaner bag sales, faster skill timing, and all nine city squares**

- **Scoped shortcuts (`games`):** Rechecks the live foreground window, process instance, and current
  shortcut configuration right before running a queued hotkey, stops physically held keys from
  firing across binding changes until released, and drops held game hotkeys while Keyboard
  shortcuts is open.
- **Combat cooldown timing:** Keeps global cooldown learning for rotations such as Corrosion Spell
  and Mind Whip isolated from travel gaps, target turnover, and slot or chat-box waits.
- **Selling collection items:** Stops routing demon/boss cores (such as Lesser Demon Core), Grass
  carp, and uncatalogued non-collection monster drops to gathering buyers before heading outside.
- **Walking assistant:** Routes all nine city square choices directly to their squares when manual
  cell coordinates are off.
- **Updater reliability and dialog polish:** Bundles `certifi` certificates for HTTPS update checks
  and standardizes dialog spacing and keyboard focus order.

**Construction scanner: send the whole report**

- New checkbox in Tools, Construction scanner: "Send the whole report, up to 1000 characters".
  It is off by default.
- Without it, a published report stops at 180 characters, as before, and ends with "and N more".
  With it, the report can be up to 1000 characters, the game's limit for a gang announcement, a
  broadcast and a system message. That fits every camp and highland a gang can have.
- The setting also applies to Copy and to schedules.
- Tested in the game: a broadcast and a system message of 644 characters and an announcement of
  629 characters went out in full. With the box ticked, the app published a real 182-character
  announcement in full, one line per place. Before, its last place would have been left out.

**The bot learns more from the game, and asks the server nothing for it**

- A piece of equipment lying on the ground in sight no longer makes the bot's whole reading of the
  game fail.
- Trips take your character's level into account from the start: the level was never read there, so a
  ride above it was planned, tried and only then left out. The bot says which ride it leaves out.
- A monster whose death the game tells by its short message counts as a kill too, and a death told
  twice counts once.
- Two different skills are pressed at least 0.15 s apart (0.12 s before, the game's own limit: one
  pressed a touch early was reported to the server as too fast).
- With the game in another language, what the game says to you is read as the server sent it.
- For what comes next, the agent also gives: the name the server sent for a being when the language
  pack shows another, players' class, team and name colour, what lies on the ground, how fast the game
  would walk you, which NPC and service a menu belongs to, and the menus the game drops without a word.
- The first login of a game is joined at once: the agent could miss the first second or two of it.
- The voice sockets the game leaves open at each login are closed, as was meant: they were never
  found, and stayed with their threads until the game closed.
- Scripts: `survey` goes from each NPC to the nearest one left instead of by name, four to five times
  less walking in a city, presses no entry that holds or explores something, and with `brief` after it
  opens only each NPC's first menu.
- Needs the new agent: let Uncle Farmer reinstall it and restart the game.

**On the way to finding NPCs in any language**

- Each time the bot talks to an NPC, it notes whether it would have found the same one without its
  name: by its place, and by the number of the service its menu belongs to. Nothing changes in what it
  does, no key is pressed for it and nothing is asked of the server. The counts stay on your PC
  (profiles\_learned_npc_checks.json: NPCs, places and numbers, no player, no character).

**Private chats: names instead of numbers**

- A conversation you began showed the other player's id when the game hadn't shown them yet. Everyone
  who says something in a channel is known by name now, your friends too once you have opened the
  game's friends list (offline ones as well), the name you typed to begin stays, and a number
  turns into the name as soon as the game shows it.
- Names are kept from one session to the next, on your PC only (profiles\_player_names.json: ids, names
  and servers, never a message, never in a report). A kept name is only shown: it never decides who a
  message goes to or who is trusted.
- Another server's players are no longer taken for this one's after a switch in the same game.

**Results: only what was bought is an expense**

- Every potion drunk was an expense at the shop's price, though most are made, given, won in events or
  exchanged for gang points: net earnings came out too low. Total expenses is now what the bot bought
  at the shops during the run, with the supplies the run bought by itself before or after farming.
- Items used up and items taken out of the storehouse are listed without a price, in farming and in the
  other jobs.
- Earlier results are shown the same way.

**Results: the farming time, the drop time used, and runs that never farmed**

- Farming time is the time on the maps farmed: the trips (to the farm, to town and back, the way back
  after a death) and the waits are no longer in it, and the gains "an hour" are worked out from it.
  A run that fights with no farm of its own (following a player) counts its whole time. The next line
  says the run's time apart from its jobs and pauses, and how much of it went to trips and waits.
- "Drop time used" says how much of the day's drop time (the game gives 7 hours a day) the run used,
  from what the character sheet says. Over a day or a week, runs from before this version don't say
  it, and the line says how many.
- Time remaining stops at the drop time too: it counted down to the daily stop only, nearly a whole day
  away when a run began, though the run ends when the drop time does.
- A run that never farmed (no kill, no time on a farmed map: a survey of the NPCs, a script that only
  walks and talks, a plan stopped on its way) is no longer farming: it is shown with the other jobs,
  under its name, and its time no longer swells a day's farming. Runs already saved are sorted the
  same way.
- A run read for minutes while it was paused and resumed could count its map's time several times
  over (a run of 8 minutes once said 4 hours on its map). Fixed, and runs already saved are brought
  back to their own time.
- The XP loser is a job of its own with its name (it said "lose_xp"), and says how many deaths it took
  and how much experience it took away. A farming run says the experience its deaths cost.
- The Show list says what "other jobs" holds: Gem Maker, selling, restocking, chores, runs that never
  farmed.

**Team tab: names and ids separated by spaces too**

- "Who may join" and "Hand it to" take names and ids separated by spaces as well as by commas or
  semicolons: "2001 3005" was read as one name, and nobody was let in.

**French: what was still in English**

- The standard buttons (Cancel, Yes, No, Close...) are in French in the Windows version too: the
  first try didn't take, the catalog was written in a way only the source copy could read. In
  Spanish, Portuguese and Turkish too.
- Turret firing, stocking shards, team monster hunting and the rest added since: every string is
  translated again.

**Server restarts: known in advance, and waited out**

- The bot reads the server's announcements (the notices menu) when a new one comes, between fights,
  and says when the server restarts: once when it knows, then 30 and 5 minutes before. It farms until
  the restart, but starts no experience card and goes into no experience dungeon in the last 30
  minutes: the restart wipes a card's bonus and would end the day's only visit.
- When the server goes away - an announced restart, a crash, or your own internet - it is waited for
  in the same game: every 10 seconds for five minutes, every minute up to half an hour, then every
  five, until the farming day ends, for six hours at most. Then the run goes on where it was, and the
  time away isn't counted in its results. A run gave up after some ten minutes before.
- A game opened again for a lost run waits for the server the same way, instead of using up the day's
  three openings in a few minutes. A game the server calls too old is opened again, to update itself.
- Before each try the bot sees whether anything answers at the server's address: the game leaves
  dozens of sockets behind for every connection it can't make. A login that got nothing from the
  server, or stands in its queue, no longer passes for the character being back.
- A server that died with the connection still open is recognised too: the world stays on the screen
  and nothing in it works. When it answers no request for a minute and a half (three and a half in a
  dungeon), the bot uses the setting menu's Switch account, as you would, and waits for the server. A
  farm went on for half an hour before, then stopped. While you log in by hand, the bot starts no
  login of its own.
- An announcement the bot doesn't understand is read out for you, and changes nothing.
- What the game itself says in the chat about the server goes to the log, and a farm without kills
  says when the server has gone silent.
- Needs the new agent: let Uncle Farmer reinstall it and restart the game.

**A character logged in from somewhere else is taken back**

- When someone logs in to the account of a character that is farming, the game puts ours out. The bot
  now says so and takes the character back at once, inside the same game, and the run goes on. If it
  is taken again and again (three times in a row without staying ten minutes), it tries every five
  minutes instead. A paused or stopped run
  leaves the character to whoever has it, and one played in another game on this PC is never fought over.
- Logging back in after a lost connection never chose the character when the server showed the
  account's characters: it waited 30 seconds, failed, and the game was closed and opened again. It
  chooses it now, and no longer takes the world left on the screen for the character being back.
- When the server won't let the account in (banned, the game too old, the PC's clock wrong...), the
  run ends with the reason, and the game isn't opened again for nothing.
- Waiting for a lost game is never silent: the log has a line each minute, and why each try failed.
- Pausing a run whose connection was gone opened one pause inside another, hundreds of times over, and
  went on with as many lines at Resume.
- Needs the new agent: let Uncle Farmer reinstall it and restart the game.

**Bosses: back as soon as any field boss dies, and a long wait farms the whole map**

- A wait away from a boss ended early only for the six bosses whose last words start with "Damn".
  The bot now knows the death line of each of the 22 field bosses, from the game's own texts - even
  where someone else speaks it (Doctor Meow Meow for Doctor's Super Robot, Blood Lord Dracula, Fallen
  Pinocchio) or the game tells it as a story (Death Worm, Barbarian Tyrant) - and goes back to the
  farm as soon as the news says the boss it left is dead. `python -m unclefarmer.engine.bosses` says
  which bosses have no death line.
- With "Fight on the way out and farm the map waited on", the wait farmed only 40 steps round where
  it came in. It now goes further the longer the wait: 0.4 steps for each second (120 steps for 5
  minutes, 480 for 20, most maps whole), so the walk back stays short next to the wait (two to
  three minutes from the far end of a 20-minute wait). A short wait stays near the door as before;
  the stronger monsters are still left alone, and the map's elite zones are now kept clear of too.

**Tools, Craft equipment** (Ctrl+Shift+Q)

- Crafts a list of equipment pieces, top to bottom, at your gang's Equipment Maker (another gang's
  by its name, or the nearest city's blacksmith; gangs are always cheaper): the level, the class,
  the piece, the quality of the recipe and how many (0: as many as there are materials for). The
  menus are walked by their commands, not their words; each fee is read before anything is spent,
  and arnebia below your reserve is never touched.
- Missing materials come out of the town storehouse and from the market (cheapest first, a most
  price for each material and a gold limit for the run), a bagful at a time; when the list is done,
  what came into the bag and wasn't used goes back into the storehouse (when it supplied them).
- Each new piece is judged on its own: the grades you tick are thrown away, a piece with a bonus is
  kept (and one whose bonus the game didn't tell), the pieces kept can go into the storehouse; a
  line can end when a grade you hunt for comes (a normal recipe makes any grade, crude to
  legendary), and the run can stop at a bonus if you want. Pieces you had before are never touched.
- The recipes come with the bot (read in the game for levels 30 to 60 and some classes above, the
  rest from a player's notes, found at the artisan by their materials and remembered). Check only
  reads the fees and spends nothing. Script command: `craft_equipment [check]`.

**Field log: the monster skills that strike us, and every stuck walk**

- The field log (`logs\field-<day>.jsonl`, in Help, Prepare a report) has a line for every monster
  skill that struck the character or its pet (kind "struck": the monster, its skill, how far it
  stood, the hit results and damage), written once even though the bot reads the last few seconds
  again and again.
- And one for every stuck walk (kind "stuck": where, toward which cell, how many in a row, in a
  fight or not), with the last monster skill that landed on the character and how many seconds
  before. Some monsters hold a character still for about 3 s and the game shows it nowhere (no
  debuff on the R key, no text for the skill): Pester (ghosts, dark souls, Undead, Wraiths), Scare
  (Jack-O'-Lantern), Sigh of Death (Necro). Spells still go; only walking stops, and the bot counts
  it as stuck and steps aside at random. A player's log can now show it. Nothing changes in how
  the bot fights or walks.

**Corpse harvesting: every fresh corpse in sight, not only our kills**

- Character settings, Fighting, Corpses has a new box, "Harvest every fresh corpse in sight, not
  just our kills": any fresh corpse can be harvested, whoever killed it, as long as nobody did it
  first. A character that kills from afar used to leave most of its Vitality unspent (a mage: 12
  harvests in some 1,150 kills). Our own corpses still come first, standing or on foot; up to 8
  of the others after each of our kills, within 10 tiles (a monster's corpse is gone in a few
  seconds, and longer walks would carry the bot off its spot), so a field full of corpses never
  keeps it from fighting; a corpse another player harvested first is no miss of ours; loot on
  the ground, NPCs, players and summons are left. Off by default.

**Daily chores: the daily shot of each gang turret this character keeps** (untested in game as a chore)

- New tab in Tools, Daily chores: "Turret firing". List the highlands whose Crystal Turret the
  character keeps. Each one fires once a game day. A turret can be in one of our gang's own
  highlands or in one our gang occupies from another gang.
- Aim at our gang's area (main mansion, mining area, lake or herbal garden; the herbal garden's
  entry is untested, as our gang has none): the bot shoots the first foreign
  player there that the game lets be shot. The shot kills that player. It never shoots our own
  gang's players, nor the names in "Players never to shoot". With nobody to shoot, it tries
  again later that day.
- Or aim at other gangs' highlands: a list of targets (gang name and highland number) with a
  percentage limit, then a list of random gangs used without the limit. Hit the turret, the wall,
  or the higher of the two. The gang's name must match the game's list exactly, capitals too.
- A highland that changed owner is skipped and said. So is one the game shows as "Occupied by"
  another gang, unless its entry is set to fire even when occupied (a checkbox when adding it,
  and an on or off item in the list's context menu).
- A target can be paired with one turret, and a turret can have several. Each turret fires at its
  pairs first, then at the targets with no pair, then at the random gangs, each in list order. It
  never fires at another turret's pair.
  The lists have Move up and Move down.
- When construction repairs in one of these highlands, the turret fires in the same visit. The
  firing chore does the rest.
- The menus and the game's answers were read in the game by hand: "already fired today", "You are
  not the turret administer", and the chat lines that tell of a shot. The bot running the whole
  chore has not been tried in the game yet.
- Script: `chores only=firing`.
- Never fired at: a highland where one of the listed turrets stands, or one our gang holds (its
  own or an occupied one, as Occupied Highlands lists them), even with "fire even when occupied".
- A turret that doesn't fire (a mistyped number, nobody to shoot, a highland lost) is tried on
  three runs a game day, then left until the next one: a farming run no longer goes to the gang
  base every time for it.
- Taking a turret off frees its targets' pairs at once in the window (they showed the old pair
  until saved, then went free unsaid); the pairing window says only the chosen turret fires.
- A slow menu is waited for, never read as an empty one: the list of our gang's areas, the
  players in one, the turret's list of gangs and a gang's highlands (a late list used to be
  taken for "its owner has changed" or "nobody can be shot"); a gang's highlands are read page
  by page. Firing stays due before farming while a listed turret hasn't fired today.

**Construction scanner: highlands taken from other gangs, and publishing after a scan**

- Before, the scanner skipped highlands your gang took from another gang. It only read your gang's own.
- New checkbox: "Include highlands taken from other gangs". It is off by default.
  In a script, add `taken=yes` or `taken=no` to `construction_scan`.
  Tested in the game.
- New checkbox: "Publish when the scan finishes, without asking".
  It sends nothing if everything is at 100%, or if nothing changed since the last report.
  Tested in the game.
  The box is a setting of the whole PC: a character without a gang elder's rights still scans
  with it ticked, and only the publishing is left out (a schedule still stops at once).
- After the last highland, the scanner no longer goes back to the highland list just to find
  nothing left. It still checks if the list has more than one page. Tested in the game.

**Daily chores: repairing highlands taken from other gangs, and one trip less**

- New checkbox in Tools, Daily chores, on the Gang page: "Also repair highlands taken from other gangs".
  It is off by default. It needs "Repair our gang's highlands" ticked too.
- After the last highland, the bot no longer goes back to the highland list just to find nothing left.
  This happened when a repair left a build unused, for example when only the wall needed fixing.
- The "Construction builds a day" field now uses Alt+B. Before, it shared Alt+C with the
  "Check only" button, so Alt+C could not press the button.
- Tested in the game with check only, so nothing was repaired: the bot went into all the
  highlands, taken ones too, and did not open the highland list again after the last one.

**Assassin: the order of its skills, from an Assassin's own logs** (the day before and after the
last change, on the same map)

- Kidney Strike, Leap Gouge ("Increase 100% Critical Hit") and Piercing Shriek multiply the
  critical hit stat; they never make every hit critical. The Assassin's log showed it: 41-42%
  critical hits every day before, 50% the day the bot opened 288 of these windows, and Relentless
  Slash crit 49% of the time inside them. The bot no longer presses only Relentless Slash after
  Kidney Strike, and it saves Relentless Slash's combos for Piercing Shriek like the others'.
- Rapid Sting is back: it hit about 42,500 a cast against Relentless Slash's 35,000 but went 62
  times in a day. It goes when it is up and 16 combos are there (8 left for a Relentless Slash),
  and Relentless Slash (about 4 combos a cast at half the hits critical) the rest of the time.
- Blade Fury Dance from three monsters round us (four before; it went twice in a day, for
  110,000-280,000 a cast on a pack), before Fan of Knives, and both inside the window too.
- Leap Gouge from 15 yards (8 before): nearer, walking up and Kidney Strike open the same critical
  hits, without a 2.5 s channel a hit can break (a player's advice).

**Help, Prepare a report for the developers: one zip instead of two folders**

- Today, the last 3 days or the last 7 days: those days' logs and field logs, the start, close and
  update logs, the menus seen, the agent's own logs of those days' games (they live in
  `agent\run`, apart from `logs`), the character profiles, plans, scripts and settings. Every
  e-mail address is replaced with `<email>`; the agent's port files and the transfer's accounts
  are never in it. A file that can't be read is left out and named in the zip's README.
- The field log now has a line for every cast (kind "cast": hits, critical hits, damage, the
  rage or combos before it; for an Assassin whether Kidney Strike's critical hits, Piercing Shriek
  and a run of Relentless Slashes were on) and for every T-key reading (kind "points"): what the
  texts can't say, a log will.

**Arnebia transfer and character chain: the change of character no longer stops** (seen in two
players' games, the cause found with the game read every tenth of a second)

- Half a second after Switch account, the window wrote the character that had just left back into
  its game's row, from a reading of a few seconds before; the transfer and the chain then logged it
  out a second time at the login screen and stopped ("logging out didn't work (the setting menu
  didn't open)"). A reading older than the game list no longer changes a row, and the transfer and
  the chain now ask the game itself who is in it before logging anyone out, never the list's rows.
- A piece missing from the Blacksmith's Breakdown Equipment list, or a merchant's Purchase list
  that doesn't open, is asked for again, 2 s apart and three times in all (as an NPC's first menu
  and a dungeon's entry are), before the transfer stops: one player's 17th piece wasn't on the
  list in time and broke at once on the next Start, and in the game a list didn't open once after
  several laps that had it at once. The menu seen goes to logs\dialogs.log, and the log says
  how far the NPC was, to tell a slow game from a character that moved away.
- The same asks for the marketplace's menu (Tools, Market) and for the Gang Entrance (the
  outer hall for the Gem Maker and Potion Maker, the inner hall for bounties, constructions and
  gathering in the gang base): both stopped at once before. A character let in a moment after the
  wait gave up is never walked out again.
- Airships and cable cars are asked three times too (two before), and a ride or a Gang Entrance
  that didn't move us is told in 5 s once no menu is up, instead of 15: measured in the game, the
  move comes 0.10-0.15 s after the menu closes (four cable cars, two airships, a Gang Entrance).
  While a menu is still up (a confirm, a fee), the wait stays 15 s at most. A dungeon's entry is
  told missed in 7 s the same way, instead of 10 (measured: in 0.10-0.15 s after its menu closed).
- The window's own lines (a tool, the transfer, the chain) go to today's log file too, with the
  time: a stopped transfer said why only in the window.

**The Assassin fights like an Assassin** (untested in game - worked out from the skill and talent texts)

- Kidney Strike and Leap Gouge open 10 seconds of certain critical hits, and Relentless Slash (its
  8 combos back on a critical hit, +30% each time) is pressed through them. Kidney Strike waits for
  8 combos to spend in its window and is kept for monsters that won't die before it pays.
- Combos are saved for Piercing Shriek (+50% critical hit for 2 minutes) while it is down (never
  with a full bar, never more than 20 s in a row); then Fan of Knives on two monsters or more,
  Relentless Slash while Shriek is up or its bonus builds, else Rapid Sting, Puncture and Slit Throat
  on a long fight, Blade Fury Dance on four monsters or more.
- The Assassin walks up to a monster itself (Automatic attack style): no more base attack pressed
  all the way in. Shadow Steps starts a walk to a monster more than 12 yards off, and Leap Gouge
  teleports to one 8-20 yards off when nothing is hitting it and there are combos for its window;
  nothing is pressed during its 2.5 s channel.
- Fixed: Blade Strike had no range, so it could be pressed at a monster anywhere; Kidney Strike and
  Leap Gouge each named the other as the one they share a cooldown with, so they never shared it;
  combos counted between two readings dropped by 8 even when Relentless Slash gave them back.

**Tools, Arnebia transfer** (Ctrl+Shift+T; its menus were read in the game, and two laps were run in it)

- Moves arnebia from a payer to the main character of the same account, through equipment, at a
  loss: the payer buys pieces (the best weapon its class can use by default), enhances them at the
  Forger (+5 by default, no rune ever), puts them in the Soul Storehouse; the main character takes
  them out, breaks them down at the Blacksmith, breaks the crystals and sells the shards. Lap after
  lap, one character after the other in one game, until the payer can't pay for another piece; it
  says what was spent, received and lost.
- Only the transfer's own pieces, storage numbers, crystals and shards are ever touched. A piece is
  bought only when the arnebia also pays for enhancing it. The lap's place is saved after every
  step: Start carries on after a stop or a lost game. Scripts: `transfer give`, `transfer take`.
- **A quicker change of character, here and in Run, Character chain**: the next character logs in
  half a second after the last one has left the game (about 2 s from Switch account to the next
  one, measured in the game) instead of about 15 s: the bot no longer waits for the game's
  connection to close, which it never does, nor 3 s before each step.

**Gathering: no lost seconds, and the Storehouse** (untested in game)

- Any action or fight key stops a profession skill, and so does the use key on the skill while it
  is going. The bot thought that key opened a "Stop" menu and took no menu for a start: now it
  presses once more when its press stopped the skill, never touches a skill that is still
  gathering, and starts it again right after a potion, a pet's command or a fight of its own
  instead of nine seconds later.
- A run that starts inside a gang's gathering area (after a disconnection, or started there)
  gathers there until the half hour ends instead of walking away from it.
- **Put it in the Storehouse instead of selling it** (Tools, Gathering, Selling): what is gathered
  goes to the nearest storehouse wherever it would be sold.

**Market: search my whole list** (untested in game)

- **Search my whole list** (Tools, Market searcher and buyer) looks for every item of My list in
  one go: each category they are in is read once, cheapest first (all goods when an item isn't on
  the market list), and each item keeps its own most a unit, when searching and when buying.
  Scripts: `market search mylist`.
- Buying now uses the most a unit of the search that found the lots, not the box as it is now:
  a value left in the box hidden for a seller search no longer held back lots found by seller.

**No second toolbox for a repair that was made after all** (untested in game)

- When a toolbox's question didn't come in time (or a repair wasn't shown in the bag), the warning
  stayed, and ten minutes later the bot used another toolbox - even when the first one had been used
  meanwhile, by a late answer or by the player repairing by hand. A player lost an Alloy Toolbox that
  way. Now the toolboxes are counted before trying again, and every 30 seconds while waiting: one
  fewer than before (of the one the bot asked with, or of all of them) is the repair, and nothing
  more is spent. A count that didn't drop, a bag that can't be
  read, or gear still broken is no proof, and the repair is tried again as before.

**Experience cards in dungeons** (untested in game)

- Once the game puts the character out of a dungeon (an experience dungeon's timer, a dungeon's end
  chest, a death), a running card is paused at once, with **Pause the card while away
  from the monsters** ticked. It used to run on until the next trip, or until the end of the run.
  A character following a player pauses it too: the game had run a paused card again on the way in.
- No more resume at an experience dungeon's door: the game runs a paused card again by itself as
  the character goes in, so the resume only spent the card on the walk in. The door is still where
  the card is looked at: with a game agent older than 74, whose character sheet shows no card inside
  a dungeon, no card is used inside unless a sheet read outside said none was running.
- In an experience dungeon, with no card running, a ticked card now starts at the first moment
  inside. The waits between looks (up to 10 minutes after "none in the bag") are cleared on the way in.
- Any other dungeon gives its experience only with its end chest, said a player: no new card is
  used while it is farmed (one was, and ran for nothing until the chest), and with none running, a
  ticked card is used just before the chest is opened.
- White Bone Cave and Bottomless pit count as dungeons for the card (and the `in_dungeon` script
  value) too: they are "instance" maps in the data.

**Keyboard shortcuts: the next game goes round from inside a game, and keys for the games only**
(untested in game)

- From inside a game, Select the next game (or the previous one) now goes round the list as it does
  in the bot's window. It used to start again from the game in front each time, so it always gave
  the same other game. Speak the selected game's status and Bring the selected game to the front
  now keep the game just selected too. Start or stop the bot still acts on the game in front.
- A third choice for where a key works: in Uncle Farmer and in the games only (`games` in
  `shortcuts.txt`). The key is held only while one of the games of the Games list is in front, so in
  any other program it does what it always did.

- File, Keyboard shortcuts has a **Press the keys...** button: a small window takes the next keys
  pressed and puts them in the Keys box, checked as typed keys are. Escape leaves it. A player asked
  for it. Help, Keyboard shortcuts lists the keys that work in the games only in their own part.

**Dungeons: never left by the bot's own doing** (untested in game)

- Every dungeon puts the player out by itself (its timer, its end chest, the time it allows), and
  leaving it loses the day's visit; players lost theirs to a run started inside one, a tool, a Before
  or After farming list, or the end of a run going to its end place. A trip that starts in a dungeon
  now farms it until the game moves the character out, then goes on from there. Its own end chest is
  still opened to go out. After 2 hours still inside, the run stops there, inside.
- A farm on the dungeon the character stands in is a dungeon's farm: no trip out for the bag, the
  supplies or the drop time.
- A wedding hall isn't left by the bot either (leaving through the Action menu loses the wedding's
  gift): the run stops there and says so.
- Walk to, following a team leader and coming to a player who called leave as before; so do secret
  rooms, the gang's areas and events.

**The drop time: only farm lines are held to it** (untested in game)

- Only killing monsters on public maps spends the day's drop time. The daily stop, and the refusal to
  start near the reset, now only hold runs with a `farm` line: the Dungeons tool, a dungeon step of
  the Before or After farming list, the Tools menu (Gem Maker and the others) and scripts that only
  run dungeons or gather run at any hour.
- A script that only runs dungeons starts even with the day's drop time used up.
- Inside a dungeon the daily stop waits until the game moves the character out.

**Bosses: back to the farm as soon as the game says the boss died** (untested in game)

- During the wait away from a boss that keeps coming back, the bot reads the game's news. When the
  boss's last words come (the game tells the whole server, for example "Fire Lord: Damn... I want to
  vaporize the person named ..."), it says so and goes back to the farm at once instead of waiting
  out the minutes. The line names no map, so it goes by the boss's name: one of the same name dead
  elsewhere brings it back early, and it leaves again if the boss is still there.

**Market: a lot chosen by its listing command, and no purchase made blind after an unsure one** (untested in game)

- A lot is chosen by its listing command, looked up in the menu at the moment of choosing: the
  entry must carry exactly that listing, in the right shape (an item's number box or equipment's
  yes or no), on one row only. Otherwise nothing is chosen and the lot isn't bought. A listing id on
  two rows of a page is read as neither.
- When the game doesn't say how a purchase went (no answer, or a quantity box that didn't take the
  number or never opened), the bag decides: what came in counts as bought, at the price read.
  When nothing came in, or the bag couldn't be read before buying, the batch stops there: the lots
  after it are listed as not tried, and the end says to look in the bag. A refusal the game says
  ("Not enough gold coins"...) is sure, and the batch goes on as before. This covers the Market
  window, the script's `market buy`, the Potion Maker's materials and Buy collection items.
- "You act too fast": the game refuses a purchase made about a second after the last one (seen in
  game). Nothing was bought, so the lot is tried again 2 seconds later, twice at most, before it
  counts as refused (the Market window, scripts, the Potion Maker and Buy collection items).
- The Potion Maker buys nothing more at the market for the rest of its run after an unsure purchase
  (the other materials, and the rounds after, are taken from the storehouse only), and counts what
  it spent from what really came.

**The game's numbers: noted as the bot sees them, and one table to ask** (untested in game)

- The game names every item, monster, skill and talent by a number, which doesn't change with the
  game's language, and keeps no list of them (looked for in the game's memory): the server sends
  each one with its name when it is needed. Uncle Farmer now notes the numbers it sees in
  `profiles\_learned_ids.json`: items (bag, equipment, and a shop's price and description),
  living monsters (name, maps, most HP), skills with their class, professions, talents by class.
  Names are kept under the game's language. Nothing about players, pets, characters, positions or
  chat is noted; nothing is sent anywhere.
- `data/ids.json`: the table that comes with the bot (491 items, 98 skills, 7 professions and the
  first monster types, checked against the game), and `unclefarmer/gameids.py` to ask it by number
  (this PC's English names fill its gaps). Players' files are folded in with
  `python -m unclefarmer --merge-ids <files>`: English names the game's texts know, conflicts listed,
  talents only checked (one talent with several numbers would mean the numbers are each
  character's own).
- First use: the Keyboard Manager names an item on a number key that is no longer in the bag
  instead of "Item type N". The rest of the bot moves to the numbers one part at a time.

**Keyboard Manager: profiles shared with a class or every character, beasts and pets on the number keys** (untested in game)

- **Shared with**: a profile can stay the character's own, or be shared with every character of its class
  (Elf, Priest...) or with every character, so a new character gets its keys back in one go. Shared
  profiles are kept in `profiles\_keyboard_layouts.json`; the class is read from the skills the
  character has learned.
- **Nothing missing stops the rest**: a skill the character hasn't learned, an item missing from the bag,
  a fusion beast or pet it doesn't own, or a key the game didn't take is left alone, and the end says
  which ones. Before, the first one stopped the whole profile, with nothing put on.
- **Fusion beasts and pets** on the number keys (the tab is now Number keys). A number key holding one
  was forgotten (a beast) or saved as "Item type 1" and then refused (a pet). They are put back from
  their bag panels. Their numbers are each character's own (seen in game: one Wind Spirit Guardian
  was 62203, another 64034), so on another character they are found by name, a pet by its exact name.
- Skills are found by the game's skill number, the same for every character of a class whatever the
  skill's level (seen in game on three Elves), else by name.
- Saving over a profile of the same name, even one hidden behind the character's own, asks first and
  says who has it ("Farm (shared with every Hunter)"); deleting a shared one says so too.
- A key that already holds the right item (a potion that ran out keeps its key) isn't named as
  missing, and a preparation skill that couldn't be bound isn't cast.
- A number key holding a fusion beast or a pet is never taken for a potion.

**Bag and supplies: sensible supplies offered** (untested in game)

- The Supplies list offered everything on a hotkey whose name held "potion", "rice roll", "food" or
  "toolbox", each to be refilled at 30 and filled up to 200. Ticked by mistake with a shop as its
  source, 200 Alloy Toolboxes cost 16 million arnebia. It now offers one row for each thing the
  character uses, picked as a dungeon run picks them (the potion named in its settings, else the one
  on a hotkey, else the strongest in the bag): its red and blue potions (the blues only with MP),
  the pet's potions and food (only with a pet ticked), a toolbox, then any other supply on a hotkey
  (pliers too, which were never offered).
- The amounts suit the item: your potions 30 / 200, the pet's 20 / 100, the pet's food 3 / 30,
  toolboxes 1 / 5, pliers 10 / 50, anything else 5 / 20; an item added by hand gets the same.
- An item no shop sells (the Super potions, crafted or from gifts, the Chef's dishes) is offered
  from the storehouse only, never to be bought.
- Offered rows left unticked aren't saved, as before.
- Sunset City's pharmacist sells no Large potions (ours or the pet's): the bot no longer goes there
  for them, two wasted trips before it learned.

**Character settings: a Bosses tab, and your own boss notice** (untested in game)

- The boss settings were a group at the bottom of Advanced, Fighting, where players didn't think of
  looking. They have a tab of their own in Character settings, after Fighting, with Leave demonized
  elites alone: keeping away from bosses, leaving the map for a while, and the chat rooms told of each
  boss seen. Every box has its shortcut letter now (the chat rooms' had none). Nothing changes in the
  profiles.
- **Your own line** for the boss notice, in any language: `%boss%`, `%map%` and `%pos%` are put in for
  the boss's name, the map and where it stands. The tab shows what the chat gets as you type. Left
  empty, the bot sends its own line in English, as before.

**Keyboard shortcuts you can change** (untested in game)

- **File, Keyboard shortcuts**: every command of the menus (Run, Game, Tools, Character, Messages,
  Plans, File, View, Help), Pause and Shift+Pause, each with its keys (or none) and where they work:
  only in Uncle Farmer, or everywhere, even inside the game. The keys are typed as text, so NVDA's
  keys never get in the way; the window says why keys can't be used, which action has them already,
  and what a key that works everywhere takes away. The new keys work at once.
- The same table is `shortcuts.txt`, beside `settings.json`, one line an action
  (`game_mute = Ctrl+M = inapp`), for players who prefer a file. A line that can't be used is said in
  the Log tab and that action keeps its default. No file: the keys stay exactly as they were.
- A key that works everywhere acts on the game in front when it is one of yours (the Games list
  selects it), else on the selected game; one that opens a window brings Uncle Farmer forward first.
- New in the Game menu, for such keys: **Select the next game**, **Select the previous game** (said
  with the character, map and bot), **Speak the selected game's status** (adds what its bot does and
  its HP) and **Bring the selected game to the front**. They have no key until you give them one.
- Help, Keyboard shortcuts lists the keys as they are now.
- A few shortcut letters of the Game and File menus that two entries shared in Urdu, Portuguese,
  French, Spanish and Turkish were set apart.

**The game's own speech: only the game in front talks** (untested in game)

- A new choice in File, Settings, Speech and language, **Whenever its window isn't in front**: each
  game talks only while its window is in front, for players with several games open. Switching to a
  game lets it talk, switching away silences it; a bot running in it doesn't change that.
- Each character can have its own choice (Character settings, Overview), which wins over the app's:
  as the app says (the default), while a bot runs, always, never, or only in front.
- Ctrl+M and Ctrl+U still hold until the next switch; a game silenced this way talks again when it
  leaves that mode and when Uncle Farmer closes.

**Fixed: settings lost when the game's server can't be read** (untested in game)

- The server (S1, S2) now comes from the game's own choice, the sign-in screen's Server row, whatever
  the route: the direct connection or any relay (Tokyo, Frankfurt, São Paulo, Singapore...), new ones
  too. Before, it came from the connection's port alone. Needs the new agent (82): restart Mist World
  once after updating.
- The automatic login keeps the player's route: a player on a relay was put back on the direct
  connection each time.
- A profiles folder copied to another PC holds `Name--S1--<id>.json`. When that PC's bot couldn't tell
  the server (a game route on a port it doesn't know, or no answer from the agent), it looked only for
  `Name--<id>.json`, made a new one from the defaults and the run lost the pet, the Before and After
  lists and the drop time. Now, with the server unknown, the one profile with a server saved for that
  name and id is the character's (with one per server, it still can't tell them apart).
- The log says when the server wasn't recognised and what the agent answered, to find out why.

**Tools, Buy collection items** (untested in game: the tests use a pretend market)

- New tool (Ctrl+Shift+L), also in the Before and After farming lists and as the script command
  `buy_collection [check]`: at the player market, the collection lots of the items you choose (fish, ore,
  herbs), cheapest first, never above the most a unit you set, up to your day's count (the game allows 500
  a day, counted from 00:00 GMT and kept for each character). A whole name only ("Milkfish" never buys a
  "Flying Fish"); lots in their first hour are passed over; what arrives is counted from the bag.
- The game's daily cap and "not enough gold coins" end the run; a lot that can't be had is passed over.
  It can sell the collection to the town's buyers when done, and when the bag is too heavy, then buy on.
- **Fixed**: the bot's own files in the profiles folder (`_game_restarts`, `_interrupted_runs`...) no
  longer show among the characters, as in Copy from another character.

**More for scripts** (untested in game: the tests use a pretend game)

- `chat <room> <text>`: a line on a chat channel (team, gang, international, global, map, nearby,
  private), with `{values}` as in `say`. A line the game refuses is said in the log; the script goes on.
- `use <item>`: an item from the bag; `used` says whether it went.
- `wait_until <condition> [timeout=<s>]`: waits until the condition is true (60 s unless said, a day at
  most); `wait_met` says whether it came true. Stop and Pause work while it waits.
- New values: `boss` and `boss_dist` (the nearest field boss in view), `in_dungeon`, `bag_pct` (the bag's
  weight, %), `deaths` (this run's); and `near("name")`, the tiles to a player in view (-1 when not).
- `chat` sends one line a room every 3 seconds at most, and cuts a line to 300 characters.
- A script that `set` a value of its own named `boss`, `boss_dist`, `in_dungeon`, `bag_pct`, `deaths`,
  `wait_met` or `used` must rename it: these are now the game's.

**Following a player: heal only, the distance kept, and more** (untested in game: the tests use a pretend game)

- A player soloing a dungeon with a tank and a healer saw the healer attack, then heal the tank too late
  when it took a big hit (an attack holds the global cooldown). New choices in Character settings, Team,
  **Following a leader**: the role while following - help the fights and heal (as before), **heal only**
  (never attacks, not even what attacks it, and a hit no longer breaks its walk off), or **attack only**
  (never heals the team); attack what comes near the player before anyone hits it, within the tiles you
  choose (off by default); help with the team's fights (on; off: only what attacks us); the tiles kept from
  the player (3; never past the heal's reach for a character that heals); monsters never attacked while
  following, by name.
- A script's `follow` line takes the same choices for one follow:
  `follow Tank role=heal distance=6 pull=8 help=off skip="Bone Dragon, Lich"`. A wrong option is said when
  the script is read.
- Copy from another character carries them with the team settings.

**Out of a cable car as soon as it arrives** (measured in game; the bot's side untested in game)

- Measured live, both ways between Underground of Tulip City and Lifting Platform No. 2: about 12 s after
  boarding the game plays the car's arrival sound (1152), and from then on the door lets us out; left
  alone, the game puts us out about 10 s later. We can walk in the cabin; only the door refuses a step
  until the arrival.
- The bot now walks up to the cabin's door on the side the car is going (from the map data: every cable
  car has one) and steps out at the arrival sound, about 10 s saved a ride. With no sound to hear (an older
  agent), it tries the door once 15 s after boarding; a door that still refuses leaves it to the game, as
  before. Airships have no door: unchanged.

**Fixed**

- The run's sound listeners no longer silence each other. The agent keeps one list of sounds a
  connection listens for, and each part set its own: once the team we lead listened for requests, the
  farm's "out of range" sound (1.2.3-dev) was never heard again. They now listen together
  (`engine/listening.py`), and a script's `sound_wait` listens for its own on top of them and leaves them
  in place after.

**Use only the skills of page 1** (untested in game: the tests use a pretend game)

- A player never uses skill page 2, but saw the bot turn to it, a loss of time while farming. New box in
  Character settings, Fighting: **Use only the skills of page 1 (never turn to skill page 2)**, unticked by
  default. Ticked, the skills on page 2 are left alone - no fight, trip or guard uses them, so the page is
  never turned there; the log names them once - and the empty keys the bot fills are those of page 1 only
  (a heal, shield, dispel or buff it needs, or the teleport skill, that is only on page 2 goes on an empty
  key of page 1; attack skills are never moved). The Keyboard Manager still sets both pages of a keyboard
  profile, and leaves page 1 shown. Reset the fighting settings and Copy from another character carry it
  too.

**A boss that keeps coming back: the bot farms the wait, and the player chooses** (untested in game: the
tests use a pretend game)

- Before, the bot walked to the door past every monster, then stood by it doing nothing for the whole
  wait, again and again while the boss stayed. Now it fights the monsters it meets on the way to the door
  (none close to a boss, ten fights or two minutes at most, then straight out), and farms the map it waits
  on, within 40 steps of where it came onto it. A trip to town for the bag, the drop time and the farm's
  own end (minutes, kills) work there as on the farm, and the results count that map's kills for it.
- The map waited on is farmed only when its monsters are no stronger than the farm's: never a town; not a
  map the map data says has monsters stronger than both the farm's and the character's level + 5; and no
  monster with more max HP than half again the most of what the farm chose to fight (an elite that attacked
  us doesn't count; one that attacks us is always fought). A boss of that map that comes close is walked
  away from. With nothing fought yet, the bot waits as before. Between two doors to leave by, one to a map
  it may farm is taken if hardly further.
- New **Bosses** group in Advanced settings, Fighting: **Leave the map for a while when a boss keeps coming
  back** (on), how many walk-offs within 5 minutes before leaving (3; 0 leaves at once), the first wait
  away (60 seconds) and the longest it doubles up to (300 seconds), and **Fight on the way out and farm the
  map waited on** (on). With leaving off, the bot keeps away from the boss on the map and farms on.
- A long wait now doubles too: the wait starts over 15 minutes after coming back, not after leaving.
- **Tell the chat of each boss seen**: four boxes in the same group, one a room - Team, Gang, International,
  Global (none ticked by default). Each boss that comes into sight is told to every ticked room, in
  English whatever the bot's language: "Death Worm (a boss) on Wolf Prairie at 105, 100". Once a boss, and
  once every 10 minutes a map at most; the log says what was sent. A character in no gang sends nothing to
  the Gang chat, and the log says so, as it does for an international room not joined. The game takes a
  Team line even without a team, which then goes nowhere.

**The game's "out of range" sound stops the attack** (untested in game: the sound was measured live)

- When an attack key is pressed at a monster the game finds out of range, it plays a short sound, again
  at every refused press: the "beep, beep, beep" a player hears, measured with the selected monster at 20.4
  to 22.5 yards for a 20-yard skill, as it moved away after a fight broke off.
- The farm now listens for that sound. Heard, the bot stops pressing at that monster, leaves it alone for
  3 seconds and goes to the nearest one, during a fight and for the shots on the way alike. The log says
  it once a monster. An older agent without sounds changes nothing.

**Character chain: several characters farm one after the other in one game** (untested in game: the
tests use a pretend window and games)

- Run, Character chain (Ctrl+Shift+C): characters in order, each with one of your plans or its Autopilot
  day, and what happens at the end (stay logged in, or close the game). No limit on the number.
- Start the chain takes the first character not done today (the game's day). Another character in the
  game is logged out first with Switch account; the chain's character is logged in by itself. A run that
  ends by itself marks its character done and the next one comes; Stop ends the chain; a failed run goes
  on to the next (twice at most per character); a lost game is opened again and the chain waits for it.
  A character done with more than 10 minutes of drop time left is done again once the others are, at
  most twice a day. The after-stop action doesn't apply between characters.
- New private message command `next`: this character is done, the next one comes. `quit game` stops the
  chain too.

**Talents for farming** (untested in game: the tests use a pretend talent master; the menu was read live)

- Character settings has a Talents page: **Change the talents for farming** (off by default), the talents
  to farm with, and **Put the usual talents back when the run ends in a town with a talent master**,
  with the usual ones. A button ticks the talents that are on now in both lists.
- Before a run sets out, the talents on are read from the game. Only when they differ does the bot go to
  the nearest talent master (a city officer, such as Chancellor Bren or Guard Captain Suke), there and
  back to the first farming map. There it switches only the talents that differ in Reset Talents, submits,
  confirms, and checks the result. A reset costs 200 arnebia for every talent point the talents put on
  take, even when nothing changes, so talents that are already right are never reset. Too few talent
  points or arnebia changes nothing, and so does a talent master that can't be reached.
- When a farming run ends by itself in a town with a talent master, the usual talents go back on, after
  the After farming list. There is no trip for that.

**Medals for farming** (untested in game: the tests use a pretend game; the way medals are changed was
read live)

- Character settings has a Medals page: **Change the medals for farming** (off by default), the medals to
  farm with, and **Put the usual medals back on when the run ends, wherever it ends**, with the usual
  ones. Medals are kept by their id, and the Contribution Medals, which all share a name, show their bonus
  once a run has read it with the details key.
- Before a run sets out, each ticked medal not worn is put on (one of its kind comes off by itself, as by
  hand), then the worn medals not ticked come off. Each medal waits for its own cooldown of about 10
  seconds while the others are changed, and every change is checked. No NPC and no cost.
- When a farming run ends by itself, the usual medals go back on, wherever it ended.
- The agent can wear or take off an equipment piece (agent 81, `gearwear <uid> on|off`), as the bag's
  equipment tab does. Restart the game once after updating.

**The nearest place is chosen from outside a gang base, secret room or dungeon** (untested in game)

- A run or a tool that started inside a gang base, a secret room or a dungeon, before the bot had seen
  where its way out leads, saw every place outside at the same cost and took the first one in the data.
  An XP loser started in a gang base went for the village on Mario Basin, a cable car and an airship
  away, with Tuneful Wetland's villages right outside. The same guess picked the XP loser's guard or
  town, the restock town, the shop to buy from and the order of the bounty officers.
- Now, when the choice would be such a guess, the bot leaves first and chooses from where it comes out.
  A way out already seen this run is used as before, without leaving. A travel item or a teleport
  spell that goes somewhere known still makes the choice from inside, so it isn't wasted.

**Gem Maker: stock shards, and keep finished gems in the storehouse** (not yet tried in the game: the
tests use a pretend craftsman, market and storehouse)

- New job in Tools, Gem Maker: "Stock shards". It buys Level 1 shards of the chosen gem at the Shard
  Broker, a bagful at a time, and puts each bagful in the storehouse, until your number, the price limit,
  your arnebia reserve, or a full storehouse stops it. No gem fees are held back, since nothing is made.
- New checkbox for "Make a gem": "Put finished gems in the storehouse". The gems of the
  target level that the job made go to the storehouse just before it gets more shards, so the bag keeps
  its room for them, and again when the job ends. They count
  toward the number asked for. Gems of that level already in the bag go too. A full
  storehouse switches it off for that job; the gems stay in the bag. Both are off by default.
- Nothing in the agent changed, and old profiles load as before.

**Bag settings copied from another character** (untested in game)

- Bag and supplies has "Copy from another character": another character's throw-away, sell,
  storehouse or keep list (with what each item leaves in the bag), its supplies, or its Full bag
  page, ticked one by one, either added to this character's lists or replacing them. It says what
  changed ("Throw-away list: 23 put in, 4 already there"); nothing is kept until Save. Sorting the
  same list item by item for each character was a lot of work.
- The character window has "Copy from another character" too: the Before farming or After farming
  list (added to this character's or replacing it), the fighting settings (never the keys; each
  skill's use only between two characters of the same class, the bot asks first otherwise) and
  the team settings.

**Fighting settings can be put back to their defaults** (untested in game)

- A character's settings file keeps every value it was saved with, the defaults of the version that
  saved it included: a default changed since stays as it was, and a player whose fights had gone
  slow deleted the whole profile (bag lists, supplies and triggers with it) to get the defaults
  back. Advanced settings, Fighting, has "Reset the fighting settings to their defaults": the pause
  between attack keys, the times and casts to give up a fight, the skill pressing, the attack range,
  the chase, the target keys, each skill's use, the fight readings and the fighting boxes of the
  character window. Keys, bag, supplies and the rest stay; nothing is kept until Save.
- "When HP stays low" acts at 30% for 3 seconds since the hearthstone flee came in (it was 25% for
  10 seconds); older profiles kept 25% / 10 s. They change once, both numbers together, when
  neither is the player's own.

**A shared plan can't slip in commands of its own**

- A line break in an imported plan's name, its stop time, its stop item or a spot's only, skip or
  patrol became a script line of its own when the plan ran: a plan named "Wolves", a line break and
  a market purchase bought on the market, and the plan editor showed nothing amiss. Every plan text
  is now kept on its own line, and Import refuses a plan with a line break in one, a stop time that
  isn't HH:MM, or an unknown patrol.

**A game logged out by "wait" is kept for its own character** (untested in game)

- During a private message's wait, the game sits at its login screen and looked signed out: a
  schedule or a run carried on for another character could log that character in there (taking
  the account that someone needed, the reason for the wait), or open a second game for the same
  character, and the two logins fought. That game is now left to its character, who logs back in
  by itself when the wait ends.

**A plan's stop time is never missed** (untested in game)

- A plan's "Stop at" time was a rule true for that one minute only: a run busy all through it (an
  MP wait, logging back in, a game opened again, a pause) farmed on until the daily stop. Once that
  time has passed since the run began (the first part's start, for a run carried on), the run
  stops at its next check.

**Opening a lost game again leaves the player's own games alone** (untested in game)

- A game closed in the middle of a run is opened again and the run carried on, and nothing could
  keep it closed: the bot opened another one every minute and a half for five minutes. Stop every
  bot (Ctrl+Shift+S) now also cancels the runs waiting to carry on, the one whose game is still
  being closed included, and the line that says the game is opened again says so.
- A lost run carried on in any game at its login screen, the player's own included; if logging in
  failed there (the player logging in another account by hand), that game was closed by force to
  be opened again. It now carries on only in a game Uncle Farmer opened itself.
- A game that came back on line by itself counted as one of the day's three openings: a few drops
  of the internet used them up, and a real freeze later that day ended the run. It no longer counts.

**A game lost while a run ends is a lost game, not a finished run** (untested in game)

- When a run stopped on its own (a stop rule, stuck, a "wait" whose logging back in failed), the
  bot first guards the character; if the game turned out to be gone, or another character had
  come in, that was taken for an ordinary error. The run then counted as one that ended by itself:
  the After farming list ran on a game that was gone, the after-stop action closed the game
  (perhaps with another player's character in it now) or shut the PC down, and the run's place,
  which a lost game keeps to carry on from, was cleared. Now a lost game stays a lost game, and
  another character in the game ends the run with nothing more done.
- The same on three ways of ending a run: the walk to the end place, the way into the gang's base
  ("couldn't get back into the gang's base - staying here") and the ways out of a stuck spot took a
  lost game, or another character in the game, for a way that failed and went on - getting off the
  beast, putting the pet away and handing the team over as that other character.

**Each character's results in a file of its own** (untested in game)

- Results were kept in results/<name>.jsonl: two characters of the same name on two servers shared
  one file, and the day's totals, the last run and the "today" private message mixed them up. Each
  character now has results/<name>--<server>--<id>.jsonl, named like its settings file. The file a
  character had under its name alone becomes its own the first time it is logged in or farms with
  this version, all of its history with it (the first character of that name to come takes it),
  and so does one saved by a run whose server couldn't be read (<name>--<id>.jsonl);
  until then it is still read as the character's. While another program holds the old file and it
  can't be moved, the runs go on writing to it, and it is moved the next time; found beside the new
  one, it is merged into it (its records first, none twice). The Results window says each
  character as "name - server".

**Private message jobs without a run use the character's own settings** (untested in game)

- With no run going, a private message's job (wait, come, a team invite...) built its character's
  settings name without the server when the Games list named someone else: it found no saved
  file, ran with the default settings, and "wait" answered it didn't know the character's account.

**"Skip this list on the first farming map" knows the drop time shares** (untested in game)

- With spots that share the day's drop time, the first spot's share may be used up when the run
  starts, and the run then begins with the second. The Before farming list was skipped by the
  first spot's map all the same: started on the second spot's map, the list ran (often a trip to
  town and back); started on the first's, it was skipped and the run went on to the second spot
  without it. It now goes by the spot the run really farms first.

**Interrupted runs of other characters are no longer lost** (untested in game)

- With several games running, each saves its place every 20 seconds in one file. When another
  program held that file a moment (an antivirus, a backup), the read failed and the save wrote
  back only its own row: the other characters' places to carry on from, and their restarts of the
  day, were gone. Such a save is now skipped; the next one comes soon after.

**Patrol points are checked, and no-go circles hold for every walk** (untested in game)

- A spot's own patrol points were walked to as typed: one in a wall or out of reach stopped the
  spot ("can't be reached"), one on a map exit walked the character off the map once a lap. Each
  point is now checked when the spot begins - walkable ground (or the nearest such cell close by),
  never an exit, in reach - and the others are said and left out; with none left the patrol goes
  at random. "Add where I stand" (points and circles) refuses a place on another map than the
  spot's: its cell was that other map's.
- The no-go circles drawn for a spot kept only the patrol and the choice of targets out of them.
  The no-kill watchdog, walking off from a boss, the chest hunt and the walks to a chest or a
  corpse now keep out of them too.

**Every row of the Games list follows its character** (untested in game)

- Only the selected game's row was read again: after Switch account in another game, its row kept
  the character that had left it until a game opened or closed. The pause key in that game then
  ran that character's last plan (logging it back in at the login screen), and the "start" and
  results private messages, Shift+Pause, come and follow went by the old name. Every game's
  character is now read again every 20 seconds, the rows rewritten in place.

**A hit no longer stops the wait for a stone or a way out** (untested in game)

- The hearthstone and the teleport stones are items, not spells: nothing a monster does stops them
  (only the Mage's and the Elf's teleport spells have a cast a hit can break). The bot treated a
  hit as one all the same: using the hearthstone, it stopped waiting at the first hit, fought back
  and used it again, three times, then said it "didn't take me home" - its own fighting back may
  well be what kept it from leaving; a teleport stone, a dungeon's or a chest's way out, or a gang
  NPC's teleport hit while it worked was taken as failed, and the stone left out of the trip. Now
  only the teleport spells give up on a hit; hit while it waits for the hearthstone, the bot drinks
  its potions but presses no attack.
- Stones take the character at once (only the teleport spells channel): a stone is now given 8
  seconds to change the map, not 25 (the hearthstone) or 15. One the game didn't take kept the
  character standing that long, up to three times.
- When HP stays low and the bot flees with the hearthstone, a hearthstone that didn't take the
  character home was counted as a flee all the same: two of them and one real flee made "fled 3
  times in 30 minutes" and ended the night in town. Only a hearthstone that takes the character
  to town counts now - or a death on the way, so that a map too hard for the character still ends
  the run.

**A trusted player can be trusted on one server only** (untested in game)

- A trusted name counted on every server, and a name can belong to another player on another
  server: a stranger with the trusted player's name could send quit game, wait, start or follow,
  and have their team invites taken. An entry of the trusted list may now name its server after an
  @ ("Kim@S1", "2001@S2") and then counts on that server only. The names and ids added in Private
  messages get the server of the character selected in the Games list; the ones listed before
  stay as they were (every server) - add their server by hand.

**A shop whose menu doesn't react is no longer written off** (untested in game)

- When a shop's "Purchase" did nothing (on one player's computer it left every shop's menu as it
  was), the bot took it for a shop without the item: after two trips it wrote off the town's potion
  seller for that item, for good, and in time every town's ("no shop sells ..."). A menu that
  doesn't open its list now counts as a shop that didn't answer: the next nearest one is tried, and
  nothing is noted against it.
- A town shop whose list really lacks the item is left out for a week, then tried again. Write-offs
  saved by an earlier version have no date and have run out already.

**A VIP keeps riding free after one ride that didn't start** (untested in game)

- A free VIP ride that came to nothing once made the bot decide the VIP had run out: it said
  "check that your VIP is still active", took the fare on every ride and left out every airship under 1000
  arnebia for the rest of the run. One such ride may be the game ignoring the menu choice, so the
  NPC is now tried once more, as any failed ride is (with the keys when the Keys box is ticked); a
  second free ride of it that comes to nothing still means the VIP is gone.

**Withdrawals, purchases and sales are counted once the bag has caught up** (untested in game)

- The game shows a change in the bag a moment after the menu closes. The restock while farming
  counted its storehouse withdrawals and purchases at once, and a withdrawal that worked could
  read "took 0": the bot then bought in the shop what the storehouse had just handed over. A sale
  counted at once could read "sold 0", its money went to the next job, and the bag trip took what
  had been sold to the storehouse. All of them now wait for the bag (3 seconds at most), as the
  deposits and Restock now already did.

**What the bag held before the run stays the player's** (untested in game)

- The bag was read once when farming began, and a reading the game didn't answer (a short drop, a
  login still loading) counted as an empty bag: everything in it then counted as picked up this
  run, and the bag rules sold, stored or threw away what the player already had. The bag is now
  read again for a few seconds; if the game still sends none, only the items the player chose a
  rule for are sold, stored or thrown that run, and the log says so.
- Equipment the same way: an unread start throws no piece away (the next spot reads it again);
  it used to throw every piece of the ticked rarities already in the bag.
- When a piece's details don't come in time, the pieces after it wait for the next sweep: a late
  answer goes by the piece's name, and could have been read as another piece of the same name's.
  That piece is kept for the run, so it holds up no sweep after.

**The Tools wait for a logged-in character** (untested in game)

- Sell the collection now, Sell shards now, Clean the bag now, Store items now, Restock now, Update
  shard prices and the Construction scanner's Scan started a job at the game's login screen. It
  logged in whichever character the Games list last named there (it keeps that name after Switch
  account), or stopped at once. Every tool job now asks for a logged-in character first: "Log in to
  the character in the game first." Walk to asks it before its destination is chosen.
- The Construction scanner still opens without a game, to read and copy the last report; Scan and
  Publish stay greyed until a character is logged in and its bot is stopped, so Publish no longer
  asks its question for nothing.
- The Market searcher and buyer opens only with a logged-in character, and its searches and
  purchases run on its own game: they went to the game selected in the Games list, another
  character when two games were open and the selection had moved.
- A tool's job starts only for the character its window was opened for, on that game. Clean the
  bag showed one character's throw-away list, and if the game closed or another character came in
  while the question was open, the other character's list was thrown away, unseen. Gem Maker,
  Daily chores, Dungeons and the other tools, Walk to, the Construction scanner and Autopilot's
  Save and start now say "... isn't logged in on that game any more - nothing was started." The
  Market window keeps its character too: another character on that game gets a window of its own.

**Construction scanner: a gang announcement with a line to each highland** (agent 80; tried in the game: an
announcement keeps a pasted line break and was sent with a line to each place, a broadcast and a system
message turn a line break into a space)

- New checkbox in Tools, Construction scanner: "Put each highland on its own line". A gang announcement
  then has the title first, then a line for each camp and for each highland, with its turret and wall
  together ("highland 80: turret 95.0%, wall 98.0%"), the least complete first. Off by default; the
  setting is kept for all characters and also applies to a scheduled announcement. Copy and the
  question before publishing show the same layout.
- A script can choose for one line: `construction_scan publish=announcement lines=yes` (or
  `auto=announcement lines=no`). For a broadcast or a system message it is ignored: the game flattens
  the lines, so they stay one line.
- The game's text boxes drop a typed line break, so the agent (protocol 80) has a new `typepaste`
  command that puts the text into the open box as the game's own Ctrl+V does, without touching the
  clipboard. An older agent sends the announcement as one line and the log says to restart Mist World.

**A run never goes on as another character** (seen in game)

- One account holds several characters, switched between in the same game (Switch account). A run
  read its character once, at its start: paused, then switched to another character by hand, a run
  went on as its own on that one, with its own restock (it took potions out of the Storehouse). The
  run now checks the game's character by its id at every reading and when a pause ends: another
  one stops it at once, with nothing more done in the game, rather than farming as the wrong
  character. Not carried on later.
- A run paused when its game closes (the player had the game) is no longer opened again and carried
  on, which logged its character back in over the one the player wanted.

**Equipment picked up while farming, thrown away by rarity** (untested in game; agent 79)

- The bag manager's Full bag page has one box per rarity, the game's own: Crude, Common,
  Sophisticated, Perfect, Rare, Legendary, none ticked. The ticked ones are thrown away every so
  many minutes of farming (30 by default) and whenever the bag is full, where the character stands.
- Only pieces picked up during the run: one already in the bag when it began is never thrown, and
  every piece thrown is written in the log with its rarity.
- **Keep pieces with a bonus** (ticked by default): before a piece goes, its details are asked for
  as the G key does, and one whose details have a "plus:" bonus is kept, as is one whose details
  don't come back.
- Read live: the bag's equipment is apart from its other items, a piece's rarity is a number in the
  game's order, and the game throws a piece away and gives its details with requests of their own;
  agent 79 has `discardgear` and `gearinfo` for them.

**A farming spot's own patrol points and no-go circles** (untested in game)

- A plan's spot can go round the player's own points, in order (**My own points, in order, round and
  round**, up to 10, with **Add where I stand**), fighting what comes near on the way, as on the
  game's patrol loops.
- **No-go circles** on the spot: no monster inside one is looked for and the patrol never heads into
  one; one that attacks from inside is still fought. **Add a circle around me** puts one where the
  character stands.
- Scripts: `farm ... points=120,80;150,90` (alone, it means `patrol=points`) and
  `nogo=26,219,45;300,40,10`.

**Private message `wait`: out for a while, then back to farming** (untested in game)

- A trusted player sends `wait 45`: the character logs out (the setting menu's Switch account), waits 45 minutes at the login screen, logs back in with the game's saved account and the run goes on, the wait counted as a pause. `wait` alone takes the minutes set in Private messages. Off unless **They may log me out for a while and back in (wait)** is ticked. Stop during the wait leaves the character out; five failed logins, a minute apart, end the run.
- No private message reaches a character that is logged out: during a wait the Games list says **Logged out for a while (N min left)** and the Pause button (F6) reads **Log back in now**, which ends the wait early.
- Logging back in after Switch account (seen in game): the automatic login took the client a logout
  leaves behind for a connection under way and never started ("timed out waiting for character
  picker"); then, logged in, the character took no key at all, the player's included: the game
  still read the sign-in screen's cursor, left on the account box, for every key. The agent now
  counts only a live connection, and puts that cursor on Log in first, as the player's own login
  has it.
- One action at a time: while a wait, a walk home or a `come` is under way, another action is answered "Busy, one command at a time. Still on: wait (12 min left)." Questions and stop, pause, resume and quit game always work.

**Chat: each international room and private channel apart** (untested in game)

- A player in two international rooms (French and English) or two private channels had both
  rooms' messages mixed in one Chat buffer, with nothing to tell them apart, and a line typed there
  went to whichever room the game had up. The game keeps every room's lines apart; the agent threw
  the room away. Agent 79 keeps each international and private-channel line's room, lists the
  joined rooms with their names (once the game has shown them), and sends into one room with
  `sayin`.
- The Chat window lists each room where International and Private channel were ("International:
  French"), with its own lines and unread count, and no buffer mixing the rooms; a line typed there
  goes into that room, and a reply into the room of the line it answers. Restart the game once for
  the new agent (with an older one the list is as before).

**The menu box on the Keys page: a moment before each choice, and shops too** (untested in game)

- On one player's computer, menus that work by hand did nothing for the bot: every shop's
  "Purchase" (6 of 6), most chests even with the second try by the keys, and a cable car once.
  By hand a menu is read for a second or more before the choice; the bot chose the moment it
  opened. With the box ticked (now **When menus do nothing (chests, rides, dungeons, shops): wait
  a moment before choosing, and try once more with the arrow keys and Enter**), every choice gives
  the menu a second first, and a shop's buying section that leaves the menu as it was is tried
  once more with the keys. Off by default: nothing changes for anyone else.
- The agent's "enter false" in these notes is what the game's Enter always answers (every menu,
  on every computer, including the ones that worked): it says nothing about a refusal. A menu left
  open is what tells.

**The run ends off the beast after the after-farming list too** (untested in game)

- The run's end gets off the fusion beast, then the after-farming list (a shard sale, storing)
  rode to town on it again, and the characters were left riding when the run was over. The beast
  is now got off once more after the list (and the pet put away, when the profile says so).

**Storing items: no more "the storehouse may be full" with room in it** (untested in game)

- A player's characters said "not stored (the storehouse may be full)" though it had room, or a
  stack of the item already. The game takes a stored item out of the bag a moment after the menu
  closes, and the bag was counted at once: the deposit read "put 0". The bag is now given that
  moment, as it already was for taking items out. A storehouse that really is full still says
  so ("item storage is full").

**A dropped connection, and a death after it** (untested in game)

- Three games lost their connection at the same second (the player's internet), and logging back
  in was given up after about two minutes: all three were closed and opened again just as the
  connection came back. Logging back in inside the same game is now tried for up to 5 minutes
  (`RECONNECT_FOR`); a character the server only took away for a while still waits one minute.
- One of them had logged back in by itself as its run was ending, and was closed anyway: a game
  lost through its connection that shows its character again is now carried on in, not closed.
  A frozen or closed game is opened again as before.
- Before each try at logging back in, the log says what the game shows - the window over the
  lost world and its last spoken lines, the game's own voice being off ("the game shows: ...");
  the window also goes to logs\dialogs.log. A failed try says why ("logging back in didn't
  work: ...").
- The character opened again died at once among the monsters, and the respawn menu came about 50
  seconds later. The death now waits 90 seconds for that menu (it waited 15); one death is counted
  once, however often the run's ending finds it; the after-farming list is left out while the
  character is still dead; and the window closer leaves the respawn menu alone (it pressed
  Escape on it, which the game ignores, and said it had closed it).

**Teleport skills on the way to a dungeon** (untested in game)

- The walking assistant - the way to a dungeon's entrance and Walk to - left the teleport skills
  out, so an Elf walked about 4 minutes from Tulip City to White Bone Cave by the cable car and the
  mine, when Elven Teleportation to West Sealing Tower lands about 40 cells from its entrance. It
  now plans with them like any trip: a Mage's or an Elf's teleport is cast when it is the shorter
  way, off the Swift beast for the cast and back on after. **Use the class's teleport skill** still
  turns them off.
- Short of the 30% MP a teleport costs, a Mage or an Elf now drinks a blue potion (up to two,
  each after its cooldown) and casts, instead of giving that place up for the trip at once.

**The daily stop no longer cuts the way back short**

- Back from a dungeon, the daily stop time came on the way to where the run started, one map
  before it: the way back was dropped, and the run ended in a cave nearby ("couldn't get there").
  The daily stop is there to end the farming before the drop time resets; once the farming is
  over, the way to the end place is walked out.
- When the way to the end place does fail, the log now says why before going to the nearest map
  without monsters.

**Menu choices the game didn't act on** (agent 78; untested in game)

- On one player's computer, choosing in a menu did nothing, again and again: chests stayed shut (24
  of 25), the airship never left (18 of 18) and a dungeon didn't let them in, while the same menus
  worked on another computer. The agent had made the choice each time, and nothing said why.
- A new box on the Keys page of Advanced settings, **When a chest, airship, cable car or dungeon
  menu does nothing, try once more with the arrow keys and Enter**, off by default: a chest still
  there after "Open the chest", a transport that didn't take us and a dungeon that didn't let us
  in are then tried once more with the keys - the cursor goes down to the entry and Enter chooses
  it, as a player does. Nothing changes where the first choice works, nor with the box unticked.
- So the cause can be found: the agent says what the game's Enter answered and what was selected
  (agent 78), the log says when the game left the menu open after a choice (with that answer, also
  in logs\dialogs.log), and what the game said is logged when a chest or a ride still didn't work.

**XP loser: as much as is worth it**

- A third choice in Tools, XP loser: the bot sets the goal and the number of deaths itself. It stops
  where a death would take less than 0.05% of the level (about 97% of it; on one character 177 deaths
  reached 95% and 234 reached 98%), and allows the deaths its forecast says, plus a margin.
- What the XP loser learns of a level (what it holds, what a death takes) is kept until the level
  changes, no longer forgotten after 7 days, and under the character itself (name, server, id).

**What a chest gave, in the log**

- After a chest is opened, the log says what it gave ("the chest gave: +9,190 arnebia, +24 Level 1
  Obsidian Shard"), so what chests are worth can be weighed against the time a chest hunt takes.

## 1.2.3

**Restock and sell shards in Dark Night City**

- Farming runs can use the local potion merchant, grocer, storehouse, and shard broker
  when starting from Dark Night City instead of travelling to Holy Blood City for them.

**Elf XP Loser picks a village with guards**

- XP Loser excludes the Elf teleport destinations when choosing a village for XP loss.

**A lost game is opened again, and runs carry on where they were** (tested in game: a game killed
mid-run and Uncle Farmer closed mid-run, twice each, carried on; not seen yet: a game that never
starts, the third restart of a day)

- A plan or script keeps its place while it runs: the line, each loop's turn, what the current farm
  has done, the run's minutes and kills, its `set` values.
- When the game is lost mid-run (closed, crashed, frozen, or the character logged out for good),
  the game is closed if needed, opened again, logged in to, and the run carries on there. At most 3
  times a game day per character. **File, Settings, Farming day: When a game is lost during a run**
  (on by default).
- When Uncle Farmer was closed under a run (by you, an update or the computer restarting), its next
  start offers to carry on, the same game day, and does so after a 10-second countdown.
- A game opened for logging in is waited for while it starts, instead of a second one being opened
  beside it (that left two signed-out games and no login); one that never starts is closed.
- A PK or target mode the game didn't take (just after logging in, the PK key changed nothing) is
  tried again while farming, every 30 seconds, up to 5 times, and said only once.
- A game whose world stopped while the agent still answers (a stuck walk with every way out failed,
  and nothing in sight moving for about 10 seconds) is taken as the game lost: opened again and
  carried on, instead of the run stopping there. A game out of memory found when a run stops counts too.
- Results: today, yesterday and the Day list are the game's days (00:00 GMT to 00:00 GMT), as is the
  `today` private message; a night farmed across the computer's midnight is one day.
- A run carried on ends with its results added up over all its parts, and says how many there were.
- French: the Kill game strings are translated.

**French translation**

- Uncle Farmer is now available in French (Settings, Language: Français), every string. Game
  names stay in English (maps, NPCs, items, skills, the Storehouse, the Shard Broker), the way the
  bot says them in its log lines, whatever the game's language pack. Script words and trusted-player
  commands stay in English too.

**Help, About shows the dev build's number**

- A dev build's About window said only the release it was built from ("1.2.2"). It now shows the
  build's own number ("1.2.2-dev.436"), as the update check and the changelog windows do.

**Team: `manage_team` sets the team up first**

- In a script, `manage_team` now does what the start of a farming run does before managing the
  team: it leaves a team another player leads and makes yours (or makes it again under its name),
  as the Team tab says. Before, the team had to be there already.

**Two maps in one day's drop time, and the results map by map** (untested in game so far)

- A plan's spot can have a share of the day's drop time: three hours on the first map, the rest on
  the second. It is counted on the game's 7-hour drop clock, so a restart in the middle carries on
  where the day is, and a spot whose share is used up is skipped. Farming spot, Farming tab:
  **A share of the day's drop time (kept across restarts)**. A plan with shares goes through its
  spots once, in order.
- Scripts: `drop_left`, the minutes of drop time left (-1 until the sheet has said). A `farm` line
  whose `until=` is already true is skipped, trip and all; ten in a row stop the run.
- Results: a run that farmed two maps or more shows them map by map (time on the map, kills and
  kills an hour, arnebia, shards, chests, deaths), and a day's or a week's results add them up.
  One map: the results are as before.

**Leading a team: a Team tab** (tried in game with three players)

- Character settings has a new **Team** tab. Everything on it is off until you tick it, and each
  character has its own choices.
- **Accept requests to join my team**: the game plays a sound when a player asks to join; the bot
  hears it between fights (never while something hits it) and lets in only the players you allow:
  your trusted players (Private messages), your friends in the game, or a list of names and ids.
  The others are left waiting, never refused, and the log names them once. Requests that came
  while it wasn't farming are taken as farming starts.
- **Remove members who go offline**: every few minutes (or only when the run passes through a
  town), the bot asks the game about each member with the info key (G); a member the game says
  nothing about is asked again, with twice the wait, before being removed.
- **Hand the team over when the run ends**, to the first of your list who is in the team.
- **Create my team when the run starts**, with its name, wherever the run starts; if your team has
  another name, it can be disbanded and made again. **Leave a team another player leads** when the
  run starts.
- **Stay in town and manage the team** after the run, until you stop it; scripts have
  `manage_team` for the same. With both ticked, the team is handed over and the bot doesn't stay
  (it stays when nobody from the list is in the team).
- If another player disbands the team or takes it over, the bot stops managing it for the rest of
  the run and says so.
- Healing teammates while following moved to the Team tab (the same settings, nothing to redo).

**Busy maps: a free target before one another player is nearer to** (untested in game so far)

- When two monsters are about as far, the bot takes the one no other player is closer to: one that
  another player stands nearer to counts as 15 steps further. Measured over an hour on Underwater
  World, 23% of those were lost to someone else, against 10% of the others. Such a monster is never
  left out (most still end up as kills), and one attacking us still comes first. The field log
  notes, for each target, whether a player was nearer to it ("rival").

**Potion Maker: a bagful at a time, into the storehouse**

- New tick box: put the potions made into the town storehouse. The Potion Maker then works a bagful
  at a time: it fills the bag with Bloods and Pelts up to its full mark, makes and fuses, puts the
  potions in the storehouse and goes again until your numbers are there. With the box ticked, the
  numbers count what the storehouse holds too, and the potions you had in the bag stay there.
- A bag over its full mark no longer matters while making and fusing: only the Bloods and Pelts
  brought in are held to the full mark, so what is already in the bag is always used.
- The gold limit for materials counts every round of the run. Not yet tried by the bot in the game.

**New: Tools, Potion Maker (Ctrl+Shift+O)**

- The gang Pharmacist makes potions from Bloods and Pelts ("Make Medicine", 50 or 45 a batch for a
  fee in arnebia, less in your own gang) and fuses 5 of a size into 1 of the next for free ("Fuse
  Medicine": Small to Medium to Large, red and blue, for you and for pets). Say how many of each
  potion you want in the bag: all 28 potions, pet potions too.
- Medium and Large potions are made from Small ones and fused up (usually cheaper), or each from its
  own recipe, as you choose. You can also fuse spare potions up to Medium or Large and keep a few
  Small and Medium ones.
- Missing Bloods and Pelts come from the town storehouse, then the market: the cheapest lots first,
  never above the most gold coins a piece you set for each material, and never above the run's gold
  limit. With no price set it buys the cheapest first.
- It never spends arnebia below your reserve, reads each fee on the Pharmacist's page before paying,
  and Check only says what it would do without making anything. Script command: `potion_maker
  [check]`; also in the Before/After farming lists and schedules. Built from one recorded hand run;
  not yet tried by the bot in the game.

**Following through team dungeons**

- A follower now helps the whole team: it fights any monster near you or a teammate that a player
  has struck, that is wounded, or that attacks it. It no longer leaves a monster alone because
  someone else is about to kill it. Followers that don't heal learn the team's names too.
- Doors that open during a dungeon (Gnome excavation plant's secret doors and others like them)
  no longer stop the follower with "no way": once nothing else gets there, it walks through.
- At the end of a dungeon the follower leaves through its own treasure chest ("Open the treasure
  chest and return"), as you do, instead of looking for a leave entry in the Action menu.
- After a death while following, it never goes back to the city by itself. It asks you by private
  message: answer respawn crystal, respawn map or respawn city. Sent before a death, that answer
  counts for every death in this follow; respawn ask goes back to asking.
- A map it can't plan its way to, or a minute without seeing you, no longer ends the follow: it
  waits and teleports to the team leader (Shift+P) as soon as the game allows. Only Stop ends it.

**Autopilot: the whole day in one window**

- **Run, Autopilot: the whole day** (Ctrl+Shift+A) shows the character's Before farming list, the
  farming and the After farming list together, and **Start the day** runs them in that order. The
  lists are the same ones as Character settings, Triggers. Every way of running it is a choice:
  - farm with the character's plan, or with the best map for its level when the day starts;
  - run the lists around the farming, or as one script of the day that you can read, change and
    schedule like any other (written once; **Write the script of the day now** writes it again);
  - start only when you press Start, or every day at a time (kept as a schedule in Run, Schedules).
- Scripts: `farm map=best` farms the best field map for the character's level when the line runs,
  and `triggers off` tells a script that does its own Before and After steps not to get the
  Triggers lists around it as well.

**Maps for your level in the plan editor**

- The Farming spot window has a new tick box, "Only maps for my level". It lists the maps whose
  monsters are from 9 levels below you to 5 above: the game's own rule for full experience and full
  loot. Ordinary fields come first, then dungeons and the rest, each with the highest monsters first.
  The game has to be running with your character logged in, so the bot knows your level.

**Speed skills on long walks**

- Wind Step and Swallow Dance (Warrior), Haste (Orc) and Shadow Steps (Assassin) were never used:
  the bot only ever pressed skills that fight. Now a walk on foot of 25 steps or more starts with
  the fastest of them that is ready. Not on a beast (a Swift beast casts nothing and is faster
  anyway), not in a fight, and never a skill you set to Never.

**Leap Slash to reach a monster**

- A Warrior only used Leap Slash with the Powerful Leap Attack talent, and then only on a monster
  already in reach. Without the talent it was never pressed. Now, when a monster is more than a
  step past melee reach but inside Leap Slash's 10 yards, with a clear line to it, the Warrior
  jumps to it instead of walking: it lands beside the monster, stunned for 2.5 seconds. Not on a
  beast, and never if you set Leap Slash to Never. The log says "Leap Slash to reach ...".

**Mages freeze the crowd before channelling**

- With two or more monsters hitting the Mage, and all of them within Frost Nova's 8 yards, the
  Mage now casts Frost Nova first. It used it only 0 to 3 times a night. A frozen monster can't
  strike, so the Ice Arrows that follow are no longer held back or broken by it: on two recorded
  nights the arrows right after such moments broke about half the time. The freeze ends when its
  5 seconds run out, when anything hurts the monster, or if it strikes anyway.

**Hunters jump ahead with Escape**

- Escape jumps 12 tiles away from where you face, and players turn first so it carries them
  forward. The bot never did. Now, on a long walk on foot outside a fight, a Hunter taps the key
  for the other way, checks that the character really turned, and presses Escape: about a second
  for 12 tiles instead of three. Only along a straight row with nothing in the way that follows
  the planned walk, and never on a beast. Escape is still kept for emergencies the same way; set
  it to "Emergency only" to stop the jumps ahead, or to Never to stop both. The log says "Escape
  to jump ahead". Agent 77: the game's own facing is read, so the jump never goes the wrong way.
  Close the game and start it again to load the new agent.
- Escape also kites now: when a monster on top of the Hunter has been hitting and HP is under
  90% (it waited for 60% before), the Hunter jumps 12 tiles away from it and keeps shooting while
  it walks back. Only when the game's facing shows the jump goes away from that monster, the
  ground behind is clear, and the target is still in range from where it lands.

**The game's own report after a dungeon**

- When a dungeon ends, the game sends a report of the visit: everyone's kills, damage and healing.
  The bot now reads it (agent 76) and adds it to its line about the visit, for example "Scorpion
  Cave: 40 kills in 15 minutes; the game's report: 46 of 46 kills, 4,581,352 damage". The game's
  count is the true one: it includes kills the bot can't see.

**For contributors: a dungeon recipe from one recorded run**

- `uv run python -m unclefarmer.recipedraft <packets log> --from 12:40 --to 13:10` turns the
  recorder's log of one hand run into a draft recipe: each map in order, where you came in and
  left, the way walked, every NPC talked to with the menu entries chosen (in the game's own words),
  timers and the end report. `--json` writes it to a file. New dungeons are to be built from such a
  draft, never from a guessed menu.
- Every Tools job (selling shards, chores, Gem Maker, dungeons and the rest) is now one entry in
  `engine/activities.py`, which the Tools menu, the triggers, schedules and scripts all run. A new
  job is one entry there.
- `uv run python -m unclefarmer.picksim` plays whole simulated cave visits with every pick made by
  the bot's own target choice and an order under test, and prints the kills of each. The bot's own
  order (nearest walk first) came out best or within a few kills of the best in both caves, for a
  caster and a melee character; going toward crowds of monsters did not help.

**Skills outside the global cooldown are used in every fight**

- Cold Winter (Mage, 20% faster attacks), Scorch (Elf, 50% more critical hits), Concentrated Will
  (Priest, 20% less damage) and Summon Spirit (Witcher, 30% less damage) are "not affected by
  global CD": pressing one costs no attack. Before, the bot kept the first two for a big monster or
  a pack and the last two for emergencies, so they were never used in any recorded night.
- Now Cold Winter and Scorch go up in every fight whenever they are ready, and Concentrated Will
  and Summon Spirit whenever a monster is hitting you and you have lost some HP (under 90%). They
  are pressed in the wait after each attack, so the attacks keep their pace. A skill set to Never
  or to emergencies only in Character settings is left as you set it.
- If you have learned Cold Winter or Scorch but put it on no key, the log now says so. The bot can
  only press skills that are on a key.

**Channelled skills wait for a gap between the monsters' swings**

- Any hit you take breaks a channel (Ice Arrow, Divine Fire, Sear), with no message, and the
  channel's time is lost. In two Mage nights, 30 to 37% of all Ice Arrows broke this way. Monsters
  swing on a fixed clock (about every 2 seconds), so the bot now remembers when each monster last
  swung at you and starts a channel only when it will end before the next swing. Otherwise it uses
  a skill with no channel: for the Mage that is Magic Sphere, which does the same damage at once.
- Tried on the recorded nights first: the rule would have held back about half of the arrows that
  broke, and half of the arrows it held back would have broken. The older idea of "no channel for a
  while after a hit" held back as many good channels as broken ones.
- The Elf's Pyroblast and Blazing Storm keep their own timing (Blazing Combo makes them instant).

**The experience caves: ready at the door, fighting from the first second**

- Every cave visit with a pet lost 11 to 13 of its 900 seconds standing on the spawn point (measured
  in thirteen visits, 1 to 15 November). The bot now gets ready at the cave's door, before it
  chooses "Enter the dungeon", where no timer runs:
  - it gets off the travel beast (or onto the fusion beast the character fights in);
  - it calls the pet, which comes in with you. A pet that can come out within three minutes is
    waited for at the door; one that needs longer is called inside as soon as it can;
  - it reads the skills, puts the long buffs up and tops up HP and MP;
  - it puts potions back on empty keys and lets a paused experience card run again. A new
    experience card is still started inside, so that none is spent when the game turns you away.
- Why it stood so long: the pet was called first, and the game ignores a "get off the beast"
  pressed right after a pet has come out. The bot then waited for its next try, 8.5 seconds every
  time. The beast is now seen to before the pet, in the caves and at the start of every farm.
- After landing inside, the bot no longer waits a second for the map to settle, and the target
  key is set in a few hundredths of a second a press instead of a third of a second.

**Kills by damage over time are counted**

- A monster that died to a damage-over-time tick (poison, burning, bleeding, a frost that keeps
  biting) after your hit was not counted as a kill: the log said "is gone, and none of our hits
  landed on it" and the results came out short. In one night of a character with such skills, 117
  kills were missed this way. The game reports these deaths in a message of their own, which the
  agent now reads (agent 75). Close the game and start it again to load the new agent.

**The log says why a monster was left**

- Every fight the bot picks and ends without a kill now records why, in the farming record
  (`logs/field-<day>.jsonl`): stuck on the way, taken by someone else, another monster came into
  reach, no clear shot, moved out of range, took no damage, and so on. Until now about a third of
  the picks ended with no kill and nothing in the record to say why.
- A search walk that starts with monsters in sight records how many there were, how many were left
  out for each reason, and where the ones with no way to walk to were standing.
- The "monsters in sight, none to fight" line names the map.
- The night report (`nightwatch.py report`) adds these up: no-kill fights by reason with the time
  each cost, monsters left out by reason, and the "no way to walk there" ones by map.
- Nothing changes in how the bot fights. The times a monster is left alone are the same as before;
  they are set in one place now instead of twelve.
- Fixed in passing: a fight the bot had to stop for on its way to the picked monster (fighting
  back) made the picked fight count as "never reached" in the night report, even when it was.
- "no way to walk there" now reads "no way to walk there, or only a very long way round". Two
  recorded nights (turkey cave and Margit Rainforest) were replayed: every monster the bot had
  called unreachable could be walked to, by a way round of 150 to 400 steps. The bot is right to
  leave those; the map data has no hole there.

**No more picking the same monster over and over**

- When the bot stops on its way to a monster because another one has come into reach, it now
  fights that one at once. It used to hand the choice back, and when the first monster was the
  shorter walk (round a corner, with no clear shot) it was picked again and the walk stopped
  again at once: the same monster up to 66 times in 3 seconds, until one of the two moved.

**Bosses and demonized elites: kept further away** (untested in game so far)

- A boss that keeps coming back is left behind for a while: after three walk-offs in five
  minutes, or with nowhere further from it to go, the bot leaves through the nearest door far
  from it, waits on the other side, and comes back to farm. The wait is 1 minute, doubled each
  time the boss is still there (up to 5). Before, it farmed on next to the boss.
- The patrol keeps clear of the bosses seen in the last minute and of the map's boss zones.
- With **Leave demonized elites alone** ticked, the bot also leaves out the monsters within
  40 steps of an elite (a fight there pulls it in), walks away from one that comes within 30
  steps, and patrols clear of it. One that attacks us is still fought.

**Keyboard Manager** (untested in game so far)

- Tools, Keyboard Manager saves named key layouts per character: both skill pages, the profession
  skills, the number-row items and the quick phrases. Capture current keys reads them from the
  game; Apply sets them through the game's own binding keys and checks each one took. Slots marked
  Leave unchanged keep what they have.
- A profile can also cast chosen self-buffs or shields when it is applied.
- Before and After farming triggers can apply a saved profile, and scripts can use
  `keyboard_profile "<name>"`.

**Treasure chests: looked for when the game announces them** (seen in game on a crowded map only)

- When the game says a chest has appeared on the map ("There's a Shining Small Chest in ... Go find
  it"), the bot goes looking for it: it stops picking monsters (it still fights back), sweeps the
  farming area on the travel beast in lanes about 100 steps apart, and opens the chest once it
  sees it. It stops when the chest is opened, by it or by someone else, when the area has all been
  seen, or after 5 minutes. Advanced → Fighting: **Look for a chest the game announces on the
  map**, with the minutes.
- The bot times every chest of its map, looking or not. Where the last three were opened by others
  within two minutes on average (Underwater World: 3 seconds to 3 minutes), it doesn't look there,
  and says so once; it looks again when chests stay unopened longer.
- A chest seen in the middle of a fight that was out of sight when the fight ended is no longer
  forgotten: the bot goes back for it, for up to 5 minutes. On Margit Rainforest, one waited three
  minutes that way.

**A run that kills nothing for a long while does something about it** (untested in game so far)

- After 10 minutes on the farm without a kill, the bot says so and walks to the part of the farming
  area furthest from where it is; after another 10 minutes, again; the third time it ends the run
  the way a used-up drop time does. A kill starts the count again, and so does a trip away or a
  long pause. Never in a dungeon. Advanced → Fighting: **When nothing is killed for a while, try
  elsewhere, then stop** (on, 10 minutes).

## 1.2.2

**No more experience cards one after another in dungeons**

- Inside a dungeon (Scorpion Cave), the character sheet doesn't show the experience card, so
  the bot thought none was running and used a new card every minute: 14 or 15 cards a visit. The
  game added each one's half hour (400 minutes left afterwards). Now, after a card the sheet
  doesn't show, no other card is used for 30 minutes. Inside a dungeon, a card seen running or
  paused before going in is kept.
- Agent 74 reads the card inside a dungeon too, where the sheet shows only the bonus and the time
  ("30% EXP bonus;29 minutes56 seconds remaining"), so the bot sees the real time left there.

**Gathering in another gang's area works again**

- Gathering in a friend's or ally's gang got into that gang's base, stood there about 15 seconds,
  said "couldn't get into the gang's base" and walked out. The game takes you straight in when you
  pick the gang's name, and the bot was still waiting for the move. Now it goes on to the area.
- The fusion beast now comes off beside the area's entrance, not inside the area, so gathering
  starts as soon as you land and none of the area's half hour goes on getting off.

**A dropped connection is noticed again**

- Agent 73: when the game's connection drops but the game keeps showing its old world, the bot
  notices within seconds and logs back in (with automatic login set up), or stops after a minute.
  One night it fought two left-behind monsters for 55 minutes, every attack refused, no kills.

**No more walking past the monsters that hit you**

- Walking to a far monster, the bot now stops for a nearer one that attacks it and fights that one
  first. Before, it walked on while being hit: a Warrior for up to half a minute, from a monster
  right beside it, and a Mage over 200 times a night. This is what players saw as "it leaves the
  monsters around it and chases far ones".

**NVDA Remote and other programs can press keys in the game**

- The game drops every key that another program sends, so nobody could play or help over NVDA
  Remote, and a controller mapper or an on-screen keyboard did nothing. With the agent in the
  game those keys now count, as the keyboard's do, while the game's window has focus.
- File, Settings, Game: "Let other programs press keys in the game (NVDA Remote, a controller
  mapper)". On by default. Untick it to have the game drop them again, as it does by itself; it
  changes at once, in every open game, without starting the game again.
- Needs the new game agent (72): the bot asks to reinstall it, and the game has to be started
  again once.

**Updates with Mist World open no longer break Uncle Farmer**

- An update that ran while a game still had the bot's agent loaded could stop half way with
  "backup verification failed: agent", and Uncle Farmer then wouldn't open at all. The game writes
  its agent logs into the agent folder all the time, so the copy changed while it was being
  backed up. The update now stops before it changes anything while a game has the agent loaded,
  and says to close Mist World. The question that offers to close Mist World before an update
  now also finds games it missed before, such as one started from a renamed game file.
- If an update fails after all, it now puts the old version back even when the agent folder
  changed meanwhile, instead of leaving a copy that never starts.
- An update no longer stops on a file that a closing app still has open, like python314.dll.

**Teleport skills find their places in the menu**

- A teleport skill (seen with Elven Teleportation) never found the place in its menu: the bot
  said "doesn't list ... for this character" for every place and walked instead. It now reads the
  place names where the game puts them, so the trip teleports as planned.

**Airships for VIPs, and potions bought in the town you are in**

- An airship's menu has one entry: free for a VIP, 1,000 arnebia for everyone else. The bot now
  takes it either way, whatever the VIP box says. A VIP who had left the box unticked was told
  "the menu has no entry like ..." twice, and walked the long way round. Cable cars, whose menus
  have a free row for VIPs next to the paying one, still follow the box.
- The bot knows what every town's pharmacist and grocer sells, read from their menus in the game:
  the twelve potions, and the grocers' pills, hearthstones, pliers, toolboxes, repair scrolls and
  Pet Rice Rolls. A menu misread once no longer marks a town shop as lacking a potion for good: a
  character in Tulip City went to Violet City for potions Pharmacist Evan sells. A town shop whose
  menu doesn't show it twice in a row is left out for it, until it is seen selling it again.
- What no shop sells (food, teleport stones, Super potions) no longer starts a trip: the bot says
  so once. Prices the game data didn't have, like the pliers', now come from those lists.

## 1.2.1

**Updates from 1.2.0 work again**

- Updating a 1.2.0 copy to a newer build stopped with "no valid recovery journal" and put 1.2.0
  back every time. The newer updater now accepts the update record 1.2.0 starts, and writes one
  that a 1.2.0 copy's rescue files can still read.
- Before a new version is published, the last releases now update to it for real, with their own
  updater. A version they can't update to is never published.

**Gang construction reaches every place, and all your highlands**

- You choose where the day's builds go: highlands, Magic Cannon, Supply Camp, East and West posts.
- Highland defences under 100% come first, then what the gang is building, then the posts, and
  last the highland defences at 100%, which the game also repairs and rewards.
- No more highland number to type: the bot goes through all your gang's highlands and comes back
  through the Teleportation circle from anywhere on the map.
- The day you join a gang, and a breed beast already fed today, no longer count as failures.
- Daily chores, City tab: exchange contribution (the kind earned at the top level, not gang
  contribution) for Contribution Chests at Guard Captain Suke, 5,000 each, up to the game's two a
  day. It is off until you tick it.
- Gathering: a minimum saturation for gangs' areas. An area under it is skipped.
- Hunting bounties are no longer a daily chore: each officer pays for bosses of his own, after your
  killing blow. Tools, Hunting bounties (script: `bounties`) asks the officers you tick, Guard
  Captain Suke included.
- Tools, Construction scanner: reads how far the Magic Cannon, Supply Camp and highland defences
  are, repairing nothing. Copy the report, or as a gang elder publish it as an announcement, a
  broadcast or a system message. A new announcement replaces only your own older reports.
  Run, Schedules, Tools can scan and publish by itself, when there is something new to say.
- Leaving a gang base, the bot walks out first instead of teleporting away, and a teleport skill
  that is on no key is dropped at once, with one message instead of one for each place.
- A window left open, such as the character sheet, no longer makes the game refuse the fusion beast.

**Gem Breaker**

- A new tool, **Tools, Gem Breaker** (Ctrl+Shift+B), and the script command `gem_breaker`: breaks the
  gem colours you tick into shards, up to the level you allow (2 at first), down to shards or to a
  level you choose, keeping as many of each as you say. Weapon and Equipment Enhance Crystals can be
  broken too, with their own boxes, and what they give and cost is read from the craftsman's page.
  It can sell shards by the bag manager's rules. The window shows what would go, and Start asks
  first. When the game says "overweight" it asks for fewer; when not even one fits it sells, if
  that is ticked, and carries on, and otherwise stops and says why.

**Fusion beasts: not for a few steps**

- On a trip, a beast is put on only when at least 30 steps of walking are left on the map. It used
  to go on at every start and right after every map change, even a few steps from the next door or
  the destination. One that is already on stays on.

**The end of a run: towns and the gang base**

- A run that ends in a city or village stays there. It used to leave for the nearest map with no
  monster zone, because the game's table lists such zones for a city's own streets: from Tulip City
  that meant going down to its underground. A run started in a town also goes back to it.
- A run started in the gang base goes back there, instead of giving up or pushing against the inner
  hall's one-way door: from the outer hall through the Inner hall Guard, from outside by the Gang
  Entrance. If it isn't let in, it says so and stays where it is. Daily chores in the inner hall
  use the guard too.

**Gem Maker: shards go to the +20%**

- From level 2, shards are now kept for the +20% instead of being made into gems four at a time,
  and the box is ticked even when the bag has none yet: a batch also uses the shards its own
  failures leave (seen in the game). They still become gems at the level asked for, and when
  nothing else can be done with them. Each level's result says how many it used.

**Gem Maker: safer batches**

- Nothing is spent until the craftsman's page names the gem being made. On a slow answer the bot
  could read the page before, with no fee on it, and go past the arnebia you keep.
- A batch the game makes nothing of is asked for again at half the size, instead of the same
  number until the job gave up.
- If the box for the +20% shard can't be ticked, the bot says so, and each level's result now says
  how many of its shards there were before and after.
- For the gem you asked for, no more tries than gems are missing, so a lucky run doesn't cost more
  than the job needed.
- **How many** has a new choice, **Until the bag holds this many**.

**XP loser: it knows how far it can go**

- Each death takes 1.81% of the experience earned inside the level (measured over 630 deaths), so
  each one costs less than the last and the next level's need can't pass the level's whole need.
  After three deaths the bot works this out from the run itself and says how many more deaths and
  minutes it will take, and warns when the limit on deaths will come first.
- A goal the level can't reach now ends the run at once, instead of after an hour and a half of
  deaths worth almost nothing. The level's number is remembered for a week, so the next run of that
  character doesn't die at all to find out.
- A new choice, **Stop when a death costs too little** (off by default, so a goal the level can
  reach is always reached; ticked, the run ends under 500 experience a death, or the number you set).
- **At the nearest village** is now the default place to die for characters that never chose one:
  about 11 seconds a death against 29 at a city.
- No potion is drunk during the run any more (the setting that should have stopped them meant
  "automatic"), running out of potions no longer stops it, and a guard that could not be hit is no
  longer reported as one that didn't strike back.

**Spanish and Turkish**

- Uncle Farmer now comes in Spanish and Turkish too (File, Settings, Language). Both cover every
  string of this version. Game names follow the game's own Spanish and Turkish packs, every
  Alt+letter shortcut is the same letter as in English, and the standard buttons (OK, Cancel, Yes,
  No...) are translated as well. The Turkish one was largely rewritten: terms are now consistent
  (Kalp taşı, depo, Parça pazarı, Dökümcü, betik, farm) and trusted-player commands stay in English
  so they still work.

**No trip to the farm with the drop time used up**

- A farming run whose day's drop time is already down to what you save (Drop time to save, or
  the plan's `keep_drop`) no longer travels all the way to the farm for the first sheet there to
  stop it: it says "the drop time is nearly used up (... min left) - not starting to farm" and
  stays where it is, as "Stop before the next level" already did.
**Fusion power comes back to 50 before the beast goes on again**

- Measured in the game: a fusion beast that is on costs 3 fusion power a minute, moving or not
  (Swift and Fierce alike), and power comes back at 6 a minute once it is off. The bot got off
  under 15 and back on as soon as power was over 15 again, so it was off within two minutes: a
  change every two and a half minutes, each one waiting on the game. Once power has run low it
  now waits on foot until it is back to 50, then rides about 13 minutes before the next rest.
  Beasts that cost no fusion power still ride meanwhile.
**Leave demonized elites alone**

- A new choice in Character settings, Advanced, Fighting: **Leave demonized elites alone**, off by
  default. The game's "demonized" elites (demonized Boar, black bear, Water Elf...) are much
  stronger than the monsters around them, and one the same level as the character can kill it,
  depending on its gear. Ticked, the bot never picks one as a target; one that attacks still gets
  fought. The demonized field bosses are kept away from as bosses, as before.
**Flee a lost fight**

- Character settings, Low HP: **Stop when HP stays low** became **When HP stays low**, with a third
  choice: **Go to town with the hearthstone, heal and come back (while farming)**. On the farming
  map, when HP stays under the mark, the bot drops the fight, uses the hearthstone, heals up in
  town (to 90%, three minutes at most), looks at the restock rules and goes back. A hit stops the
  hearthstone's cast: one that doesn't take the character home leaves it fighting on. Without a
  hearthstone it says so once and fights on. The third flee within 30 minutes ends the run in town.
  **Fight on** stays the default; a profile that had the stop ticked keeps it.
- The low HP mark is now 30% for 3 seconds by default (it was 25% for 10 seconds, nearly dead
  already for a flee). Profiles that were saved keep their numbers.

**Toolboxes: one per warning again (a 1.2.0 bug)**

- Since 1.2.0 the bot checks that a repair really happened. It only believed a used toolbox when
  the toolbox's level limit covered the character's level. But the limit is the gear's level, not
  the character's: a level-69 Mage wearing level-60 gear is repaired by a Small Toolbox. So every
  such repair was "couldn't confirm the repair", the warning stayed, and the bot used another
  toolbox every 10 minutes all night (29 Small Toolboxes in one night, where 1.1.0 used one or
  two). A toolbox the game uses up now counts as a repair again. When the bag can't be read to
  tell, the warning is dropped too: the game warns again if the gear is still worn.

**Several kinds of experience cards**

- Character, Settings, Fighting: the experience card list became one tick per card (1.3x, 1.5x,
  1.75x, 2x, 2.5x and 3x), each with how many the last scan saw in the bag. When no card is
  running on the farm, the bot uses the strongest ticked card it has, so a character can finish
  its 2x and then burn the small cards looted from chests on the way. A ticked card that runs out
  stays ticked, and the next one looted is used. Cards that aren't ticked are never used. The
  card chosen before is the one ticked.

**The skill page turns with the game's own key**

- The bot always turned the skill page with Caps Lock, the game's default. A player who gives
  that job to another key in the game's options (Space, for example) had every Caps Lock thrown
  away by the game: the page never turned, and the skills on the other page were pressed on
  empty keys. An Elf with two skills on her second page cast only those two for a whole night
  (88 casts an hour, a kill every 80 seconds). The bot now reads the page key from the game's
  key settings like the skill keys, and says which key it uses when it isn't Caps Lock. Caps
  Lock stays the key when the game names no other.

**Experience dungeons: a missed entry is tried again**

- Getting into an experience dungeon had one go. If the entrance's menu came late, had no
  "Enter the dungeon" row, or the game took more than ten seconds to move the character in, the
  day's visit was written down as used and not tried again until the next game day. When the
  move in came late, the bot even walked out of the dungeon again for the end of the run. The bot
  now has three goes at the entrance, sees a late move in before trying again, and writes the day
  down only when it got in or the game said "already entered an experience dungeon today". After
  three failed goes it says so, and the next run tries again.

**Airships and cable cars that need a level**

- Below an airship's level, its administrator opens no menu: the game only says "Go to Violet
  City; requires Level 76 or above". The bot waited for a menu, said "didn't answer", tried once
  more and only then went another way, about 20 seconds lost on every trip (a character under
  level 76 heading for Margit Rainforest from Tulip City, every time). The bot now knows the level
  of every airship out of a capital and doesn't plan one below it: Giant Rock City to Sunset City
  26 and to White Sand City 36, Tulip City to Moon City 56 and to Violet City 76, Holy Blood City
  to Gouging Knife City 66 and to Dark Night City 86 (the flights back need none); the cable car
  from Giant Rock City's underground to Tulip City's needs 45, to Holy Blood City's 60. A ride that
  turns the character away for its level anyway is left out at once, said ("the Airship
  Administrator on Tuneful Wetland takes only level 76 and above"), and not tried again for the
  rest of the run.
- Dark Night City and Gouging Knife City now fly back to Holy Blood City: their administrators
  were missing, and from Dark Night City the bot walked out through skeleton basin, four times
  longer. Holy Blood City's own two airships now land where they really do, not in the middle of
  the map.
- Every fare is known now: each airship takes 1000 arnebia, and the cable cars to and from the
  Lifting Platforms are free. A character with less than 1000 arnebia in the bag no longer plans
  an airship it can't pay for.

**A shop that doesn't answer no longer ends the run**

- When a potion ran low while farming, the bot went to town to restock, and one shop or
  storehouse that didn't answer ended the whole run. It happened on the way between maps and
  after a bag trip too, and on a bag trip a Shard Broker that didn't answer did the same. Now the
  bot says what it couldn't do, skips that errand and goes back to farming, as "Restock now"
  already did; the item is tried again later.
- A storehouse that doesn't answer leaves the item to the shop instead of skipping the shop too.
- A shop that doesn't answer is passed over for the next nearest one, and isn't remembered as a
  shop that doesn't sell the item. When none answers, the bot says so instead of "no shop near
  enough lists it".

**No trip to town and back when a run starts on its farming map**

- **Skip this list when the run starts on its first farming map** (Character settings, Triggers,
  Before farming) is now ticked by default, and ticked once for every profile saved before. A run
  started where it farms goes straight to farming; the farm loop still goes to town by itself
  when a supply runs low or the bag is full. Untick it to run the list on every start.
- **Update shard prices** in a Before or After farming list no longer walks to the Shard Broker
  when the prices were read less than 8 hours ago, by any character on the PC: it was the job
  that sent a run started on its farming map to town and back for prices read minutes before.
  The Tools menu and the `update_shard_prices` script command still read them every time.

**A full storehouse**

- A full storehouse still takes more of an item it already holds, but turns away an item it holds
  none of: the game says "item storage is full". The bot now hears it, says which items stay in
  the bag because the storehouse is full (not that it "may be full"), and stops walking them back
  to the storehouse on every bag trip of the run. Taking something out of the storehouse makes
  room, so the bot tries them again after that.

**Market searcher and buyer (Tools, Ctrl+Shift+K)**

- A new window for the player market (the Ansible Space-time Marketplace). It lists what is for
  sale by category: each item with how many lots, how many in all, the cheapest and usual price,
  and how many sellers. The first time, press "Refresh the market list": the bot walks to the
  nearest marketplace and reads every category (about a minute or two). Until then it shows a
  starting list that came with Uncle Farmer. Names show the way your game's language pack shows
  them.
- Search by item (one or several names, or a custom name), cheapest first (it stops as soon as
  the prices pass your most a unit), by seller ID (it looks at each lot's details, remembers every
  seller it has seen, and stops as soon as all 10 lots of a seller are found), or browse a
  category. Finds show up while the bot reads. Searched items and sellers are remembered.
- Two tabs, Search and Results, and the Search tab shows only the boxes the chosen kind uses.
  Results grow in place while the bot reads (the row you are on stays put), and the total is
  spoken at the end. The character stays at the marketplace after each search, so the next one
  starts at once.
- Tick the lots you want and how many of each, then Buy: one question names the lots, items and
  gold coins in all. Each lot is found again by its listing number, even after it moved to another
  page, and bought at the price you saw (a lot's price can't change). Lots still in their first
  hour are never bought. A spending limit and "Check only" are there too. Each lot ends as bought,
  gone, only N left, over your most, over the limit, or not bought with the game's own words.
- Scripts: `market scan`, `market search`, `market seller`, `market buy` (docs/SCRIPTING.md).
- Agent 71: `detail` presses the details key (G) on a market lot the game's own way, so the seller
  comes back without a key press.

**Draw Blood, Skinning and Cut Flesh: walking up to the corpse**

- Corpse harvesting only took corpses within 4.5 steps of where the fight ended, since the game
  takes the skill only from close by. A character that fights from afar kills about 18 steps off,
  so almost every corpse was left (one night: 12 harvests in about 1,150 kills), and even
  close-range characters often ended a few steps too far. Nothing in the log said why.
- Now the bot walks up to the corpse first, as the game's own key does: up to 20 steps away, never
  to one near a boss, and still only between fights. A fight on the way comes first. The new
  choice in Character settings, Fighting, Corpses, **Walk up to corpses further off**, is on by
  default; turn it off to harvest only the corpses within reach, as before.
- A corpse of yours that is left (too far, near a boss, or harvested by someone else before you got
  there) is now logged, once for each reason in a run.

**Gathering outside: the pet helps, and the way home has no fights**

- While fishing, mining or collecting herbs at an outside place, the bot now keeps your pet out and
  looked after, as it does while farming (the pets ticked in Character settings): it helps kill
  what comes, and a monster that goes for the pet is fought too. Summoning the pet or giving it a
  potion stops the gathering for a moment, as your own potions do; it starts again by itself. In a
  gang's area nothing changes: the half hour there is left to the game.
- Once gathering is over, the way home - to the buyer to sell, then to where the run ends - is
  walked as the walking assistant goes: no stopping to fight, not even what attacks you, riding
  your Swift beast past it, with potions still keeping you up. The trips while gathering (to the
  place, and to sell and come back when the bag fills) still fight as before. A script that farms
  after gathering ends as a farming run does.

**No more "_learned_" names in the list of characters**

- What the bot learns as it goes (dungeon entrances, item weights, teleport places, airship
  landings, where guards stand, how much experience a level holds) is kept in files next to the
  character profiles, and each of them showed up as a character in the profile list. They are left
  out now.

## 1.2.0

**XP loser: die at the nearest village**

- Tools, XP loser has a new choice, **Where to die**: at the nearest guard (as before), or at the
  nearest village. The game brings a dead character back at the last town it walked into, so the
  bot walks into the village first; its gate guards stand a few steps from there, so each death is
  much quicker: on Tuneful
  Wetland a death took 11 seconds at Aria Village against 29 at Tulip City, whose guards stand far
  out past its streets. The villages come from the game's own map table (16 of them, from mettle
  village to Orchid woods Village). A village with no guard to fight is left for the next nearest;
  and if the game brings the character back somewhere else, the bot says so and dies at the
  nearest guard instead.

**Automatic login picks the character's server**

- A scheduled script's `login` now selects the saved character's server (S1 or S2) before signing
  in with the saved account, so a character on the other server is found. `login "Name - S2"`
  works as `login "Name - S1"` does. The game has to be started again to load the new agent (69).

**The fusion beast after a death**

- Right after a death the game refuses a fusion beast without a word, and a refused press made
  the next try wait for the game's gap between two fusion changes: the XP loser stood still about
  ten seconds after each respawn before its beast came, then rode up to the guard just to get off
  again. The beast now waits until six and a half seconds after the death and goes on at the
  first press, so the character rides off a few seconds after it is back.

**Sales counted in the run that earned them**

- The arnebia a sale brings in is counted in the results again. The game takes the shards out
  of the bag first and pays a moment later: when the money came in after the sale was over, the
  results put it under the next job (for example "Updating shard prices"), and the farming run's
  earnings left it out. Selling shards, selling fish, ore and herbs, and selling to a shop now
  wait for the money (three seconds at most).

**Settings and learned data survive a busy disk and two writers at once**

- A settings file another program held open for a moment (an antivirus, a backup) was taken
  for a broken one: it went to settings.json.corrupt and the defaults were saved in its place.
  A file that can't be read is now left alone, read again after a short wait, and nothing is
  saved over it until it can be read. The same goes for the character profiles.
- The sound silencer, the scheduler and the main window each saved the whole settings file, so
  one could put back a value another had just saved (the daily stop time, the sound list). A
  save now writes only what its holder changed, onto the file as it is then.
- A run saving what it learned (the hearthstone's square, gathering places) no longer puts back
  the character settings as they were when it started: changes made while it ran stay.
- A run whose results couldn't be saved (a full disk) left the window saying it was already
  running until the app was restarted. The run now always ends; the results are still shown in
  the log, and the failure is said.
- A scheduled run whose save failed was taken for done and never started. It now starts at the
  next look, once.
- The results window could fail with "dictionary changed size during iteration" while a run
  was adding to them.
- The game's options file (mw.exe.vmoptions), the learned dungeon entrances, item weights and
  landings, the daily chores' list, shard prices and survey records are written whole or not at
  all, and two saves at once no longer lose one of them.

**Safer updates**

- Uncle Farmer no longer seems to freeze after a download: the update is prepared in the
  background ("Preparing the update to ..."), and the window closes by itself once it is ready.
  Closing it meanwhile waits for that, and pressing Update again starts nothing twice.
- A connection cut in the middle of GitHub's answer is now an ordinary "update check failed"
  instead of silently ending the update check.
- A read-only file in the Uncle Farmer folder (for example data/game_texts.json) stopped every
  update half-way, after a minute of retries. The update now names the file at once, changes
  nothing, and works again once the file is writable. Read-only leftovers of such a failed try no
  longer block later updates.
- Leftovers of an earlier update are cleaned up reliably: a stale "update in use" note of this
  copy, or of a long-gone program that Windows gave the same process number, no longer keeps
  the update folder for hours.
- An Uncle Farmer folder whose name has brackets in it ("Uncle Farmer [2]") is no longer taken
  for an incomplete copy.
- An update archive far larger than any release, or one the disk has no room for, is refused
  before it is unpacked; a checksum GitHub gives in an unexpected shape stops the update instead
  of being skipped.

**XP loser attacks the guard with your basic attack**

- The XP loser pressed whatever skill was on your first attack key, once. For a Hunter that is
  often Escape, which jumped away from the guard. Other first-key skills started no fight at all,
  and the guard was left as "didn't strike back".
- It now uses your class's basic attack: Bash, Valiant Strike, Blade Strike, Arcane Shot, Magic
  Sphere, Fireball, Retribution or Shadow Arrow. If that skill is on no key, it is put on an empty
  one first. If it is on the other skill page, the page is turned. It is pressed again every second
  until you fall, so a press the game drops (just after getting off the beast) no longer ends the try.
- The log says which key it attacks with.

**The walk to death wormhole finds its circle**

- The walking assistant reached hidden water cave but never found the death wormhole's circle:
  the game calls it "Wormhole teleportation Circle", a name that doesn't start with the
  dungeon's, so the bot walked past it. The circle's name is in the dungeon list now.
- The five circles of hidden water cave (death wormhole, wolf head mountain, bubble cube, ice
  maze, Herbal Mountain) have their places now, measured in the game: the walk goes straight to
  the right one instead of trying each stone room in turn.
- When none of the marked entrances is the dungeon's circle, the log now names the other
  circles seen on the way, so a circle with an unexpected name is easy to report.

**Every class's talents, as the game lists them**

- The Warrior's defensive talents were missing (Defensive Stance, Sturdy Sentry, Defensive
  Barrier): the Orc has talents of the same names, and only the Orc's were kept. The Warrior has
  its ten talents again.
- The Orc's Defensive Stance carried the Warrior's text; it now says it can't be used with
  Rampage Stance, as the game does.
- Talents whose text says "Require ..." all say which talent they need (four Hunter and Mage
  talents and the Warrior's Precise Block didn't).
- The gang talents (Imperious, Focus, Ravage, Havoc, Anger, Brutal ... and their Aggressive and
  Defensive ranks) are in their own Gang group instead of the general talents, with the second
  "Anger (Aggressive)" rank that was missing.
  These are the talents a gang develops at its Head of inner hall (gang Affairs Management, Gang
  Skill Management), three per gang at most.

**Fourteen more dungeon entrances placed**

- The entrances of fourteen dungeons are in the dungeon list now, read in the game: the walking
  assistant goes straight to them instead of trying each entrance marked on the map.
- Three of them couldn't be found before: open sea, space battleship and Treasure pavilion
  stand in the south-east of far off regions, far from the two entrances the game's files mark
  there ("none of the entrances marked on far off regions is the open sea circle").
- Lisa's Ukulele has no circle: you go in by talking to Villager Lisa, which the bot now knows.
- The others: Dryad Jungle, zagrama canyon, Machine Fortress, Silver Peak, bottomless pit
  (Valley of Luxuriant forests), fully mountain, Machining plant (far off regions), graceful
  mountain (water curtained cave), Baru Grottoe and Elemental Maze (thousand miles of rivers).

**Stop before the next level**

- For characters you keep at their level: Character, Settings, Fighting has a new group, **Drop
  time and experience**, with **Stop before the next level** (off by default) and how much
  experience the next level must still need (100,000 by default). The character sheet is read
  after every kill; once the next level needs less, Uncle Farmer says so, leaves the monsters and
  ends the run. The After farming list runs next, so the XP loser can win some experience back.
- A run that starts with the next level already that close doesn't set out: it says so before
  the Before farming list and does nothing else, instead of going all the way to the farm.
- Inside a dungeon it only says so, once: leaving would lose the visit. It doesn't go into an
  experience dungeon once the next level is that close, and the day's cave is still yours.
- A plan's When to stop page can set it for that plan, in place of the character's setting, as
  it can the drop time to save; scripts have `keep_level <experience>` (0: no such stop).
- **Stop when the day's drop time runs out** and **Drop time to save** moved from Bag and
  supplies, Full bag, to the same new group in Character, Settings, Fighting, beside the other
  reasons to stop. Your settings stay as they were.

**From a secret room, the nearest shop is the one outside the door**

- A run that started inside a secret room chose its Shard Broker, storehouse or other shop as if
  every city were as far: leaving a secret room puts you back where you came in, which the map
  data can't say. A room entered from Tulip City sent the bot by cable car to central plains'
  Shard Broker, right past Tulip City's. It now leaves the room first, then picks the nearest one
  from where it comes out, as it already did from a gang base.

**A start again on the farm goes straight back to farming**

- Character settings, Triggers, Before farming has a new tick, **Skip this list when the run
  starts on its first farming map** (off by default). After a Stop, starting the plan again where
  the character was farming used to run the whole Before farming list first - Update shard prices
  always walks to a Shard Broker, so that was a trip to town and back every time. With the tick,
  a run that starts on its first farming map leaves the list out and says so.

**XP loser stays in all mode, and puts your PK mode back**

- Guards strike back only when hit in all mode, but a walk to the guard could switch the PK mode
  back to your profile's (a monster in the way, a ride's NPC), so the hit came in a peaceful mode
  and the guard never answered. The XP loser now keeps all mode for the whole run and checks it
  right before every hit.
- When the run ends - done, out of guards, or stopped by you - your PK mode is put back. After
  Stop it used to stay in all mode ("please set it back by hand"). On a map that holds its own PK
  mode, Uncle Farmer says which mode to set once you leave it.

**Updates start Uncle Farmer again**

- After an update, Uncle Farmer opens again by itself. The updater is its own small program now,
  `bootstrap.exe`: it waits for Uncle Farmer to close, has the files replaced, starts the updated
  `UncleFarmer.exe` and closes. `UncleFarmer.exe` is the program itself again, the one you start.
- If an update was ever cut off (a power cut, a crash), starting `UncleFarmer.exe` hands it to
  `bootstrap.exe` first, which finishes it or puts the old version back, then starts Uncle Farmer.
- Dev builds from 2026-11-14 on (where the program was `UncleFarmerApp.exe`) can't install this
  update themselves: unzip it over the folder once by hand.
- Why it didn't open again before: after an update, the recovery check that runs before Uncle
  Farmer starts always refused to run in the built program (it looked for the wrong file name, and
  the folder's short name "UNCLEF~1" didn't match "Uncle Farmer"), so nothing was started.
- An update no longer fails to start on a slower PC: the new copy may take up to 30 seconds to get
  ready (it had 5, and a freshly unpacked build needs 3 to 6), and the two programs no longer
  trip over each other's hand-over files ("Access is denied").

**Fewer duplicate buttons and menu entries**

- The Plans menu keeps New plan and New script. Edit (Ctrl+E), Duplicate (Ctrl+D), Delete, Export
  and Import are on the plans list's context menu (the Applications key or Shift+F10).
- Bag and supplies: the Move to Keep, Store, Sell and Throw Away buttons are gone; each list's
  context menu moves the selected item.

**Trigger lists and scheduled tools**

- Character settings, Triggers: Before farming and After farming are ordered lists now. Each step is
  a tool or a saved script, can be switched off, moved up or down, wait up to an hour before the
  next step, and be marked DETERMINISTIC (if it fails, the rest of the list stops, and before
  farming, farming doesn't start). The old ticks carry over in their old order.
- Schedules has Tools and Triggers tabs: a tool or a whole trigger list can run on a schedule by itself.
- A step that farms (Dungeons, or a script with a farm or dungeon line) keeps the daily stop: it
  isn't started between the daily stop and the drop-time reset, and it stops at the daily stop like
  any farming run. Only the waits between steps may run past it. A scheduled Dungeons run keeps it too.
- When an After farming step fails, it is said and the run counts as failed, but closing the game or
  shutting the PC down still happens, since farming itself ended by itself.
- A saved list that can't be read says where to fix it, and Character settings still opens.

**No town trip right after throwing things away**

- When the bag filled up and the bag manager's rules threw things away right where you farm, the
  sheet could still show the old load for a moment, and the bot went to town anyway. It now reads
  the load again for up to 3 seconds and keeps farming once it is under your mark. A bag that is
  really full of things you keep still gets the trip (or stop) you chose.

**Gem Maker: make most finishes each level first**

- Making the most from the bag no longer moves up a level while gems of a lower level could still
  be combined (left over after a batch, or kept by a protected failure); it combines those, and
  turns leftover shards into gems, first. One or two gems that can't make a combine stay, as do
  the gems you keep.
- Making a set number of gems still uses only the tries that number needs.

**Golden Pegasus**

- The Golden Pegasus fusion beast (Swift, speed +3.2, level 100) is known now: the bot rides it to
  travel, gets off it for a fight, and offers it in "Travel on fusion beast" after a scan. It was
  newer than the bot's list of beasts, so it was never chosen.
- When the only fusion beast that could carry us is one the bot doesn't know yet, the log names it
  once a run and asks for its description, instead of only saying there is no Swift beast.

**Teleport stones**

- With "Use teleport stones and the hearthstone from the bag" ticked (Character, Settings, Travel),
  the bot also uses the stones of the villages and ruins outside the cities: Soul Burial Village,
  Plague Abyss, Orchid woods Village, City of the Ancient tower, mist gods Ruins, West Sealing
  Tower, Hermit Camp, East Sealing Tower and portal of the demon world. A West Sealing Tower stone
  goes straight to ancient Sealed Land, where the White Bone Cave is entered.
- The seal Teleportation stone (West or East Sealing Tower, or the portal of the demon world), and
  the Black Gold stone's fifth place, City of the Ancient tower (next to the way into ancient
  Sealed Land).

**Travel**

- Map exits whose landing the game's map data doesn't give no longer send the bot round in
  loops. On the way to ancient Sealed Land, the small hall of Ancient Ruins looked like a short
  cut and the bot went in and out of it for a minute before giving up.
- The six landings of Ancient Ruins' small hall and of Plague Abyss back into Ancient Ruins were
  measured in the game and added to the atlas. The atlas only carries each arrival's marker,
  sources, point and walkable area; the bot works out its port and its routes to the map's other
  ports when it reads the atlas, so they never go stale.
- An exit with no landing in the data is taken to land beside the door it stands next to, as the
  measured ones do. Where the bot really lands through one is learned and kept in
  profiles/_learned_landings.json, and the log gives it as the atlas line to report, so it can be
  added to the atlas for everyone.
- An exit the same trip already went through is left out of the next plan, so no loop through
  one can go on.
- A landing further than a few cells from where the atlas says (a measurement gone wrong, or a
  game update) is said in the log with the corrected atlas line to report. The bot goes on from
  where it really is either way.

**Dungeons**

- Tools, Dungeons has two more experience dungeons: the White Bone Cave (level 90, entered at
  ancient Sealed Land, reached by the cable car; tested: 204 kills in a visit) and the Bottomless
  pit (level 80, entered at Valley of Luxuriant forests; untested so far). The highest cave my
  level lets in picks them too.
- Starting a dungeon run while already inside one of the caves (after the bot or the game was
  restarted mid-visit) now hunts on until the game moves the character out, instead of leaving.
  The end place "where the run started" then ends on the nearest map without monsters.
- When the game turns the character away because the day's experience dungeon is used, the bot
  says so.

**Experience cards**

- Character, Settings, Fighting, Experience cards: "Experience card to keep running while farming".
  Choose which card: the list holds only the cards the last scan found in the bag (1.3x, 1.5x,
  1.75x, 2x, 2.5x, 3x), with how many you have, or None. On the farm, a paused card is resumed, and
  when none is running a card of the chosen kind is used - only that kind, never a stronger one
  from the bag. When that kind runs out, the bot says so once and keeps farming without a card.
- "Pause the card while away from the monsters": a running card is paused when a farming run
  travels to another map - to town for potions or repairs, back after a death, home at the end -
  and when the run ends. It runs again once farming starts on the farm. A pause costs a minute of
  the card, so a card with under a minute and a half left is not paused, and nothing is paused in a
  dungeon (the game doesn't allow it there). Both off by default.
- The bot reads the card's state and time left from the character sheet and pauses or resumes it
  the way the sheet's own entry does, so it never presses it the wrong way.
- Needs the new game agent (60): restart the game after updating.

**XP loser**

- Tools, XP loser (Ctrl+Shift+X), for a character that shouldn't level up: say how much experience
  the next level should need at least, or how much to lose. The bot finds a guard - in sight, where
  one was seen before, or in the nearest town - switches the PK mode to all mode, hits the guard
  once and lets it kill the character, with no potions, heals or fighting back. It respawns in the
  city and goes again until the character sheet shows the goal.
- It stops at the goal, after the most deaths you allow (30 unless you say), or when dying no
  longer costs experience. The pet is put away first and the PK mode put back at the end.
- Guards seen are remembered, so the next run knows where to go.
- Also a Triggers job (before or after farming) and a script command, `lose_xp [check]`.
- Not for a black-name character, who can lose worn gear when dying: the bot reads Morality from
  the character sheet and refuses to start for one.
- Only guards outside a town's safe zone are fought (the ones in front of the gates): the guards
  walking the streets can't be, and no attack works from inside the zone. The bot switches to all
  mode before it looks, stands outside the zone, gets off its fusion beast, and walks right up to
  a guard when a wall is in the way. From inside a town it heads for the town's edges first.

**Safe zones**

- The bot now knows every safe zone in the game - towns, villages, the zones in front of some exits
  - from the game's own map table (data/safe_zones.json). Standing in one, no attack key works,
  and nothing standing in one can be fought.

**Teleport skills**

- A Mage's Teleportation (city squares) and an Elf's Elven Teleportation (Soul Burial Village,
  mist gods Ruins and the other high-level lands) are used for travel whenever they make the trip
  shorter. They cost only mana, never an item.
- The bot walks out of a town's safe zone first, deals with anything attacking (any hit breaks the
  10-second channel), gets off its fusion beast, presses the skill and picks the place from the
  game's list. A skill on no key is put on an empty skill key. A teleport counts only when the new
  map arrives; a broken channel means fight, then try again, and after three broken tries the bot
  goes another way.
- Each character's list of places is learned from the game's menu the first time, since it grows
  with the skill's level. Nearest-shop choices count the teleport too.
- Character, Travel: "Use the class's teleport skill (Mage, Elf)", on by default.

**Corpse harvesting**

- Character, Settings, Fighting, Corpses: "Harvest the monsters we kill with the learned Draw Blood,
  Skinning or Cut Flesh". The bot finds which one the character has learned in its profession skills
  and casts it straight through the game, the way the game's own key would: no Z, X or C key needed,
  nothing to bind, and nothing selected. Between fights, with nothing attacking you or your pet, it
  takes the corpse of a monster it killed in the last minute, within the game's reach, once per
  corpse, the nearest first.
- The cast is held for a moment and then let go, as a key press is. The first test night sent it
  once and never let go: the game then treated the character as still attacking, every walk
  failed until the next fight (hundreds of "stuck" lines, hearthstones, an early stop), and casts
  sent in the short pause after a kill were mostly ignored.
- It stops for the rest of the run when Vitality runs out (the game says "lack of vitality"), or
  when the character sheet's Vitality is down to the number you set. It never spends diamonds.
- If the game answers none of four casts in a row, the bot says so and tries again five minutes
  later. A character with no corpse skill is told where to learn one. Off by default.
- Needs the new game agent (61 or newer): restart the game after updating.

**Treasure chests**

- Farming now opens the treasure chests that turn up on the map ("There's a Shining Small Chest in
  Margit Rainforest..."). A chest in sight is walked to, selected, and opened with Enter and "Open
  the chest", once any fight is over; never one near a boss, nor one more than 80 steps away. The
  bot says each chest it opens, and the results count them. Before, the bot took a chest for a
  town NPC (it has exactly an NPC's HP) and walked past it. On by default; Advanced, Fighting,
  "Open the chests that turn up while farming".
- `chestwatch.py`: a read-only watcher that writes down what the agent sees of chests (and of
  anything else that isn't an ordinary monster), the game's chest broadcasts and what the bag gains,
  for whoever teaches the bot more about chests.

## 1.1.0

**Shooting while walking when farming**

- Character, Settings, Fighting: "Shoot monsters in reach while walking to the next one". Dungeons
  already did this; now field farming can too. A character that fights from afar shoots whatever it
  would fight that comes into reach on its walk, instead of stopping for each one. It never shoots
  monsters outside the farm area, bosses, or monsters another player is killing, and never on a
  trip. Off by default. A character that fights from close by is told it can't use it.

**Pausing**

- A pause of more than two minutes no longer ends the run as "lost the connection to the game"
  when it goes on: the game's agent dropped a link that asked nothing for two minutes, and a paused
  run asked nothing. A paused run now checks in every 30 seconds, so a pause can last as long as
  you like.
- Moved the character while paused: going on, the bot now plans its walk again from where you
  left it on the map (and says how far it was moved), instead of pressing on along the old line
  and maybe calling itself stuck.

**Polson Wetland and lava**

- Polson Wetland without Poison Immunity: a trip through it now gets on a fusion beast (any kind)
  and crosses, fighting nothing on the way, instead of refusing to go. A trip that ends there goes
  with a spoken warning. Leaving it is never refused.
- The volcanic caves' lava lake and magma, which take HP from whoever stands in them, count as
  walls: the bot walks, stands and fights on the islands, and shoots monsters in the lava from the
  shore when they are within reach.

**Repairs**

- The Alloy Toolbox repairs again: a character whose level wasn't known yet used the cheapest
  toolbox, a toolbox the game turned down was never followed by a stronger one, and gear a Small or
  Large Toolbox left worn counted as repaired. Now the level is read first, an unknown level takes
  the Alloy Toolbox, and a toolbox that can't do it hands over to the next, stronger one.

**Prices**

- The shops' prices of Pet Rice Roll (1,000), Hearthstone (10,000), Small Toolbox (20,000), Large
  Toolbox (40,000) and Alloy Toolbox (80,000) arnebia, with the game's descriptions. Results cost the
  ones used up, the bag manager shows them, and restocking buys only what your arnebia pays for.

**Triggers and storing**

- Tools, Store items now: puts the bag manager's Store list into the storehouse, nothing else.
- Character, Settings, Triggers: Sell shards, Clean the bag, Update shard prices, Gathering and
  Store items, each with its own tick before farming and after farming. The after-farming ticks
  moved here from Travel and pets, keeping what you had ticked.
- Script command `store_items`.

**Windows**

- Settings, Updater: all the update settings, this copy's version, and Save and check for updates now.
- Tabs that hold more than the window shows now scroll, and windows never open bigger than the
  screen (on a small screen the Fighting tab's Gear choices were out of reach).

**Also in this version**

- Results: any day's results (Yesterday or a day you pick), casts and damage for each skill, and
  healing done to yourself, your pet and others. Spoken results say the time farmed and the drop
  time left first.
- Characters with the same name on different servers keep separate profiles, chores and state.
- Elf: Ignition is used only right before Pyroblast or Blazing Storm with three fire elements, and
  a Fireball critical hit with Flame Combo makes Fire Impact ready at once.
- Sorcerers and Priests cast their dispels on themselves (Shift + key), so their debuffs come off.
- Shard and collection sales are much faster, and bag-rule discards go in one step each.
- Travel: walks round one-way gates, no false "no way" after a map exit, the Holy Blood City cable
  car is paid for, a free VIP ride that goes nowhere is paid for instead, and share trips pick the
  instructor cheapest there and back.
- After a fight the beast is mounted again, travel no longer wastes buffs, and skipped monsters are
  forgotten after a death or a map change.
- Daily chores fixed from recorded runs; the Gem Craftsman no longer leaves the gang base first;
  the Equipment Enhancer never offers rings, medals, badges, emblems or bags.
- Fixes for crashes on map changes and at start, kill counts from the last run, locked log files,
  summer-time schedules, and game languages (equipment names, Shard Broker wording).
- Needs the new game agent (58): restart the game after updating.

## 1.0.1

**Sharing settings and plans**

- Character, Export character settings and Import character settings: a character's settings
  (combat, keys, potions and the rest) saved to a file and loaded into another character or another
  copy of Uncle Farmer.
- Plans, Export plan and Import plan: a plan saved to a file and loaded elsewhere.

**Results**

- Results show Time used and Time remaining (to the earliest known end: the plan's time limit, the
  stop time or the daily stop), and earnings so far, total expenses and net earnings.

**Gem Maker buying**

- The Gem Maker buys from the market in batches worked out from the room in your bag, your arnebia
  and the game's 2000-at-a-time limit, and takes a bagful from the storehouse at once. A job that
  is really blocked stops at once and says why.

**Telegram group**

- Help, Join the Telegram group opens the players' Telegram group, where you can talk with other
  players and the developer. The Contact the developer window has a button for it too.

**Help**

- Help, Commands for trusted players and Script commands (Help menu and the script editor) are no
  longer empty in the built app. The build stripped the texts they show; it keeps them now, and
  the build's self-test stops a build that lacks them.

**Pets**

- The bot turns on the monsters next to your pet as soon as the pet loses 2% of its HP within 3
  seconds (about one hit), instead of 8%: it no longer lets the pet take a beating before it
  defends it.

**Group skills**

- Area skills are chosen by damage: each one counts once for every monster it would hit, and goes
  whenever that beats the best single hit. Out in the field they waited for three monsters close
  together (two in a cave), so casters hardly used them there: a Witcher only fired Shadow Arrow.
  Now two monsters are usually enough, and one when the area skill hits hardest.
- Area skills are weighed against each other by damage too, not by how many targets they could
  take: an Elf in a pack no longer casts only the 3-second Blazing Storm and now uses Fire Surge
  whenever it is ready. Area skills whose text gives no damage (Blizzard, Icicle) still wait for a
  pack.

**After farming**

- Character, Settings, Travel and pets: "Automatically sell shards after farming" and
  "Automatically clean the bag after farming", each on its own (both off). Ticked, Sell shards now
  and Clean the bag now run by themselves, one after the other, when a farming run finishes by
  itself - never after Stop. A failure in one doesn't keep the other from running, and the Tools
  menu still runs both by hand.

**Gem Maker**

- A lucky run where no gem breaks no longer keeps the Gem Maker going round. A combine that works
  gives no shard back, so the boost shard is only asked for while the bag holds one, and a combine
  the game didn't carry out (asking for a shard that wasn't there) no longer counts as a failed
  try: the Gem Maker said it had made progress, went back to the craftsman and tried the same thing
  again, up to 40 times ("make the most of my bag": 12). Now a try or a round that changed nothing
  in the bag ends it, and the log says why. When gems break, it works as before.

**Travel**

- Temporary: no trip goes to Polson Wetland, or through it to the Underground Water Cave or the
  sailing port, unless the Poison Immunity talent is activated (its poisoned ground hurts
  otherwise). The run stops before anything moves and the log says why. Every other trip is as
  before.

## 1.0.0

**Repairs**

- Sell shards, Update shard prices and Clean the bag now no longer repair gear that is fine. The
  game keeps an item's last "about to break" warning for as long as it is open, and each new run
  took the one an earlier run had already repaired for a new one, spending a toolbox. Only
  warnings that come during the run count now; gear the game shows as broken is still repaired.

**Fusion beasts**

- A fusion beast goes on only after 6 seconds without an attack on you or your pet (any hit or fall
  in HP starts the 6 seconds again). Getting off a Swift beast for a fight is never held back.
- A beast the game refuses is tried again after a minute, then two, four... up to ten minutes,
  instead of every minute, and the refusal is logged once. Pressing stops as soon as an attack
  starts, so a fight is never kept waiting.

**Pets**

- When your pet's HP falls fast, the monsters right next to it are fought first, even when the
  game didn't report who hit it, until its HP has stopped falling for 6 seconds.

## 0.9.1

**Travel**

- Routes leave out a cable car or airship whose fare is more than the arnebia in the bag (VIP rides
  are free), instead of walking to the NPC and being turned away. With no arnebia reading, every
  ride is still planned.
- With "Use airships" off, the nearest shop or craftsman is judged without airships too, as the
  trip there is made.
- A transport entry in the data that is missing its map or landing is left out instead of stopping
  the route plan.

**Chat**

- Agent 54: a chat line no longer shows a stray letter or number before the sender's name
  ("2magoestelar"). The agent read part of the sender's id into the name for about one player in
  four, whoever they were; it now reads the name where the game itself does. Names that start
  with a number keep it. Uncle Farmer offers the new agent at start (close your games first).

**Menus**

- Agent 55: every NPC menu's entry is chosen where it is, in one step, instead of a walk down the
  list one key at a time (each press read the menu again and made the game speak the entry). The
  agent first checks the menu is still the one the bot read; if it isn't, nothing is chosen and the
  bot walks to the entry with the keys as before.
- Walking with the keys goes the shorter way round: the game's menus wrap, so an entry near the
  bottom is reached by going up past the top. Across a 30-entry menu that's half the presses.
- A shop or Shard Market item the bot has found once is picked by its id after that, without
  reading the list again: selling a shard in three lots reads the market's list once instead of
  eight times.

**Updates**

- Settings, Updates, Release channel: **Master** (stable releases, the default) or **Dev**
  (development builds of the dev branch, made by GitHub for every change: the newest changes, and
  they can break). The choice is kept after a restart, and each channel only offers its own builds.
- The update log is now `logs/update.log`, with the other logs, and says more: each check, the
  download, unpacking, installing, cleaning and what went wrong. The old one moves there by itself.
- The `update` folder is emptied and removed after every update, failed or cancelled ones too, and
  old downloads no longer pile up in it. It is never cleaned while an update is using it, and
  nothing outside it is ever deleted.

## 0.9.0

**Schedules**

- Bot, Schedules (Ctrl+Shift+H): start a plan or script for a character at a set time, once,
  every day or on chosen days. Each time runs once; a time missed while Uncle Farmer was closed
  is not run later; a busy game waits up to 15 minutes. History says what happened each time.

**Results**

- Arnebia spent on the items used up: each item's unit price, how many were used, its cost and the
  total. Shop prices are the shop's fixed ones; shard prices are marked as estimates.
- A run saved twice is counted once.

**Help**

- Help, Contact the developer: the address to write to for questions, ideas or donations, with
  buttons to write an email or copy it.

**Shards and shops**

- Tools, Update shard prices: reads the nearest Shard Broker's prices into the price list. Only
  prices that check out are kept; the rest stay as they were. Script command `update_shard_prices`.
- Agent 53: the Shard Broker's list, its buy and sell menu and a potion seller's list are chosen in
  by their verified rows, after checking the menu, the item and buy or sell, instead of a key per
  row. A menu that doesn't match is chosen in by its text as before; a buy or sell menu for the
  wrong shard is never answered.

## 0.8.1

**Gang base, gem making and shards**

- Leaving a gang base: the bot walks out through the gang base's own exit (the south edge of the
  outer hall). It used to look for a "leave" entry in the Action menu, which a gang base doesn't
  have, so every trip out of the gang base stopped with "no way from ...".
- From inside the gang base, the nearest storehouse, market or craftsman is chosen from the city
  you came in by, not always Mario Basin.
- Shards are sold at the Shard Broker of the city you are in. Mario Basin and Holy Blood City's
  brokers were missing from the list, and central plains' and Tulip City's were skipped because
  of the counter in front of them.
- From the inner hall, which is walled off from the exit, the bot says so instead of "no way".

**Tools**

- Sell shards now: sells the shards the bag manager says to sell, at this city's Shard Broker
  or the nearest one.
- Clean the bag now: shows your throw-away list, asks, then throws away only what is on it,
  keeping the number each rule keeps.
- Both are script commands too: `sell_shards` and `clean_bag`.

## 0.8.0

**Travel**

- Airships: after boarding, the bot now waits on the airship until the game lands it, instead of
  trying to walk off the airship every few seconds. It then plans the rest of the way from where
  it landed. A ride that never lands in 3 minutes stops the run instead of walking about.
- Airship and cable car administrators: the target key switches to NPCs before talking to them,
  and goes back to the mode you had before.
- NPCs and other players standing in the way are walked round from the start.
- Attacked while travelling: the bot stops, fights on foot (no fusion beast while it is
  attacked), then walks on to the same place.
- Long straight walks are no longer called "stuck" after 60 seconds.

**Pets and fights**

- Priest and Sorceress: the heal now really reaches the pet. It used to be pressed a moment too
  early, so the game dropped it and pet potions were used instead.
- A monster attacking your pet is fought first.
- A monster killed by your pet or another player gets no more skills cast at it.
- A monster the game won't let you select (inside rock, behind a wall) is left alone longer each
  time, instead of being walked back to every 10 seconds.

**Restocking**

- "Refill when fewer than 30" now means 30 or fewer. Having 199 of 200 no longer sends the bot
  to town, and nothing is topped up at the start of a run unless it is down to its minimum.
- A restock trip does everything in one town, the one you are in if it can, and never goes on to
  another town for a shop.
- A restock that can't get anything (no arnebia, the storehouse is out) is said once and not tried
  again every 30 seconds.
- After the bag trip the log says "back to ... after the bag trip" instead of "died or moved?".

**Scripts, settings and results**

- `monsters` in a script can be multiplied, divided, made negative, and used with abs() and
  round(). Numbers like nan or 1e999 are a script error instead of a crash.
- Scripts, settings and results files saved by Notepad (with a byte order mark) are read
  correctly instead of being reset or losing their first line.
- A broken results line no longer spoils a whole day's or week's report.

## 0.7.2

**Updates**

- The downloaded Uncle Farmer now knows it is the downloaded copy. 0.7.0 and 0.7.1 took
  themselves for a copy run from the source code: they never looked for a new version at start,
  and Update said "update it with git pull". This version looks at start and installs updates
  again. Copies of 0.7.0 and 0.7.1 can't find it by themselves: download it once by hand and
  unpack it over your Uncle Farmer folder. Updates after this one arrive by themselves.
- bootup.log's first line now says "packaged build" for the downloaded copy.

## 0.7.1

**Logs**

- Two new files in the `logs` folder say how each start and each close of Uncle Farmer went:
  `bootup.log` (settings, language, the window, the hotkeys, the update check, the agent, then
  "ready") and `teardown.log` (stopping the bots, the message and chat readers, the hotkeys and
  the timer, then "closed"). A step that fails is there with its whole error; a start that died
  half way says at which step, even when the window never opened. A bot that doesn't end within
  5 seconds of closing is noted there.
- Closing now also stops each game's chat reader, and a step of the close that fails no longer
  keeps the window from closing.

## 0.7.0

**Updates and the agent**

- Uncle Farmer looks for new versions again (at start, and Help, Check for updates), on the
  project's GitHub releases. It had stopped looking when the old address went away.
- An update no longer stops at "close every Mist World window first": it asks, and on OK closes
  the games itself, then updates. Start the games again afterwards.
- When the agent needs installing again, Uncle Farmer says why when it starts. That happens when
  another tool removed it from the game's settings, when the game loads another Uncle Farmer's
  agent, or when an open game started without this version's agent. Press OK: every Mist World
  window closes (through its own close button, or ended after 20 seconds) and the agent is
  installed again. Settings, Install offers the same for games that are open.

**Voice messages**

- With two games open, the game's auto-play no longer turns every voice message slow and deep in
  one of them. Both games save a message to the same file, so one could read it while the other
  was rewriting it; the game's player then opened its next sound at the wrong speed and kept it
  until the game closed. The agent now has the player open each message at its own rate and skip
  one it can't play. Restart the games once for the new agent.
- If you liked the deep voices, untick "Fix the speed of voice messages the game plays by
  itself" (Settings, Speech and language): the games play as before, right away.

**Pets**

- Priests' pets get their Pet Rice Rolls. For a Priest the game's points key (T) sends one more
  byte than for other classes, so the agent never took the answer as ours, never learned the
  pet's amiability, and never fed it. The new agent reads it (restart the games once); until
  then, the pet's description is read again every few minutes instead.
- A Priest or Sorceress heals the pet in fights too. The heal was only tried while the global
  cooldown was still running, so in a fight it never went off and the pet lived on potions. Now
  it takes the place of an attack when the next press is due and the pet is under its mark.
- The pet's heal is never given up for the whole run any more. If it doesn't raise the pet's HP
  3 times running, pet potions take over for 5 minutes, then the heal is tried again. Whatever
  keeps it from going off is said once in the log: the game wouldn't select the pet (with the
  game's reason), the agent can't select in this game, or the heal's attack page couldn't be
  turned to.
- The same for teammates while following: heals that raise nobody's HP rest 5 minutes and are
  tried again (no more "no more teammate heals this run"), the reasons are said once, and
  teammates are healed in fights too, at the moment a press is due.

**Dungeons**

- One cave a day per character, as the game allows: Tools, Dungeons now has one choice, a cave or
  "The highest cave my level lets in" (the default), instead of a list to tick. A character that
  has had its cave today isn't sent to another. Old settings keep the first cave that was ticked.
  The caves at levels 80, 90 and 100 will join the same list.
- Faster from one kill to the next (a Hunter's Scorpion Cave: 380 kills on 10-29, about half the
  casts its cooldown allows). A fight now ends the moment the game's report of our cast shows the
  monster at 0 HP, instead of at the next look up to 0.4 s later. A monster shot dead on the way
  ends the walk to it at once. (The short stand after each shot that players see is the game's:
  it holds a character still for about 0.7 s after every cast, keys held or not.)
- In a dungeon a monster the game won't let us hit is left after two refused tries instead of
  three: in a Scorpion Cave visit such monsters cost up to 5 s each.
- Area skills, for every class, count what they would really hit, by the shape their own text
  gives: an arc in front (Multi Shot, Rapid Arrows, Ice Storm, Ice Orb, Icicle, Fire Surge, Blazing
  Storm, Holy Light Wave, Fan of Knives), straight ahead (Sweep Attack, Flesh Cleave, Rampage
  Hack), a ring round you (Whirlwind Slash, Blade Fury Dance, Frost Nova, Divine Nova, Dead Toxin)
  or an area where they land (Blizzard, Skeleton Explosion). Before, every one counted only the
  monsters round the target: in that cave run Multi Shot went off 37 times of the ~150 its
  cooldown allowed.
- Every class that fights from afar (Hunter, Mage, Elf, Priest, Sorceress) shoots on the way with
  instant skills only: a channel such as Pyroblast or Blazing Storm breaks as soon as it walks on.
  The quicker move to the next monster after a kill works for every class.

**Fighting** (from a contributor's changes)

- A skill set to Never is no longer cast behind your back: when the skill picker finds nothing, the
  bot presses the strongest attack you allow that is off its cooldown (or waits), instead of the
  profile's attack keys, which cast whatever sits on them.
- A panic shield that works outside the global cooldown (Concentrated Will, Summon Spirit) comes out
  at once instead of waiting for the cooldown to end.
- A heal or buff the game refuses (no mana, no rage) no longer gets the monster written off as one
  the game won't let the bot hit.
- When the skill page can't be turned, the fallback uses the strongest skill of the same kind on
  the page that is up, not simply the first one on it.

**Scripts**

- `dungeon <cave>` goes to that cave (`dungeon Spider cave`), one a day; Start in Tools, Dungeons
  names the chosen cave in its script, so a stale profile can't send the run elsewhere.

**For developers**

- CI/CD: `master` (production) and `dev` (development). Every pull request into either and every
  push to them runs, at the same time and each once, the static checks (ruff, pyright), the tests
  with their coverage floors, pip-audit of `uv.lock` and the Java agent's build and tests, on
  Windows with Python 3.14; a push to `dev` or `master` is then built into the Windows app, only once every check
  passed, and uploaded as an Actions artifact (`UncleFarmer-dev-<commit>` or
  `UncleFarmer-master-<version>-<commit>`) with its SHA-256 and `build-info.json`. See
  CONTRIBUTING.md, "CI/CD".
- The built app checks itself without a window (`UncleFarmer.exe --self-test report.json`), and a
  build stops if its folder or zip lacks anything it must hold.
- Python 3.14 is the only supported Python (`requires-python = ">=3.14"`); 3.11 is no longer
  tested. The build keeps Nuitka's compile cache between runs, so a build that changed a few modules
  compiles only those instead of all of them.
- `requirements.txt` and `requirements-dev.txt` for running from source with pip: the exact pins
  of `uv.lock`, with hashes, made by `export_requirements.py`; a test fails when they fall behind
  the lock.
- `check.py --only ruff,pyright` (or `--only pytest`, `--only agent`) runs just those steps.
- `build_exe.py` no longer falls back on a UPX folder on one PC: UPX comes from `UPX_DIR` or PATH,
  else the build stops and says so.

**Restocking**

- Potions (and grocer goods) are bought at the nearest shop that sells them, not always in Giant
  Rock City. Only Apothecary Phillips's menu was known, so farming Flaming Mountain meant a trip
  past Holy Blood City and Butterfly Valley to Giant Rock City and back. Now every town's potion
  seller counts, nearest by travel first; one whose menu turns out not to list the item is
  remembered and the next nearest tried, and what each shop stocks is learned
  (profiles\_learned_shops.json).

**Runs**

- The dungeon, daily-chores and gathering settings no longer share the defaults' own lists: a
  change in one run's settings could leak into every later one.
- After a teleport the map is read again after the character: when the two disagree, the game was
  still changing maps, and the bot waits.
- A run no longer stops with "noplayer: id ... not in the entity map" when the server drops your
  own character for a moment (it did mid-fight on a laggy server, and put it back seconds later).
  The bot now waits up to a minute for it.

## 0.6.0

**Dungeons** (Tools, Dungeons, Ctrl+Shift+G)

- Scorpion Cave and Spider cave, each once a game day, for as many kills as their 15 minutes give.
  Learned from a hand run of each: where they are entered, the menu, the timer, and how the game
  moves you out at the end.
- Before setting out it tops up the pet's blue potions, Pet Rice Rolls and your own blue and red
  potions (25, 3, 50 and 30 by default) from the storehouse or the shop, and doesn't go if they
  are still short, unless you say go anyway.
- Inside it never stops: it takes the nearest monster within 90 steps (simulated visits showed
  the chase range, not the loop, decides the kills: 5 to 13% more for a caster than farming's
  40), uses area skills on two monsters close together, drinks instead of resting, and keeps the
  pet out, healed and fed - the pet that is out, when none is ticked. Nothing sends it out early.
- Kills now include the pet's, as the game counts them: in the first Scorpion Cave run the game
  said 298 and the bot 286, the pet having struck the last blow on 22.
- Shoot while walking (on by default): a character that fights from afar shoots whatever comes
  into reach on its way to the next monster, instead of stopping for each one. One hit kills a
  Scorpion, and simulated visits made about half as many kills again this way.
- Pet: the pets ticked in Character, Settings (else the one that is out), no pet, or one pet just
  for the caves.
- Then the next cave, and at the end back where you started it, or the place you choose. It waits
  for the game to finish moving it out first (a hearthstone used during the move was lost).
  Scripts: `dungeon`, `dungeon check`.

**Fighting**

- Attack keys are never switched faster than the game takes them: it throws away a press that
  comes within about 80 ms of a press on another attack key, and a cave fight once cast nothing
  for five seconds that way.
- Inside a dungeon a monster that takes no damage is only skipped itself; its whole kind is never
  written off (that left a whole cave alone after one lost fight).
- The fight results count only the run's own fighting, not a fight played earlier.

**Gathering** (Tools, Gathering, Ctrl+Shift+F)

- Fishing, mining or collecting herbs, whichever the character has learned: gangs' Lakes,
  Mining Areas or Herbal Gardens first - your own gang's and other gangs' by name, in the order you
  choose, each once a game day - then outside at your own places ("Add where I
  stand") or ones the bot knows, the best area for your level and the skill's rank.
- Before setting out it looks at the bag's load and says when the bag is full (less than 1,000
  left; you can change it), sells first if you let it, and never enters a gang's area without room.
- It starts the skill as players do (Right Ctrl, Start, Confirm). In a gang's area it leaves it
  to the game for the half hour; outside it drinks, heals and fights back, then starts again.
- It fights whatever attacks it and starts again on its spot, sells the collection to the
  Aquaculture, Ore or Herb Buyer when the bag fills and comes back, and stops when Vitality runs out.
- Tools, Sell the collection now: sells fish, ore and herbs from wherever you are, keeping what
  Bag and supplies says to keep. Scripts: `gather`, `sell_collection`.
- Outside it gathers until Vitality runs out, or until it is down to the mark you set (read from
  the character sheet).
- The game agent (version 50) reads each profession skill's rank and the sheet's Vitality. Restart Mist World after the
  update so it loads the new agent.

## 0.5.0

Uncle Farmer's first release in its new home. Everything below is new since 0.4.0.

**Fighting**

- Skills are pressed through the game itself, not the keyboard: nothing you hold in another window
  (NVDA's Ctrl, say) can turn a skill into something else. Turn it on or off per character with
  "Press skills through the game, not the keyboard".
- Every class fights from its own base attack's distance, read from the skill's own text.
- A monster that another player is about to kill is left alone instead of walked to.
- Only a monster that actually strikes you or your pet counts as attacking you. Monsters fighting
  other players no longer pull the bot out of its farming area.
- Healers heal the player they follow and the team in sight.
- Potions that aren't on a hotkey are drunk from the bag in the middle of a fight too.

**Daily chores** (Tools, Daily chores, Ctrl+Shift+D)

- Bank income, hunting bounties, free pet rebirths, the gang donation and construction builds,
  and sharing arnebia in the secret room, each once a game day. The bot remembers what it did, and
  can do them before the day's first farming run.

**Bag and results**

- Shards can go to the storehouse too (Bag and supplies, Shards: Store).
- Results count every shard picked up, and say how many of them were thrown away, sold or stored.
- Gem making, enhancing and chores are kept apart from farming, inside a farming run too. Results,
  Show switches between farming and those jobs.
- Nothing is counted while a run is paused: what you kill or pick up by hand is yours.
- Contribution, experience and the drop time are read after every kill, without the sheet's key or
  window.
- The report puts time, kills and contribution first and the fighting details last.

**Safer and steadier**

- Uncle Farmer finds the game folder by itself, and no longer asks to install an agent that is
  already installed.
- Your quick phrases are never written over: codes go on empty slots only, and only when the bot
  can see the character's phrases.
- A game that answers slowly no longer leaves the bot reading every answer one step behind: the
  run stops cleanly instead.
- A key held by one controller (the message helper walking, say) is never let go by another.
- Uncle Farmer looks for new versions on its GitHub page when it starts (Settings, "Look for a new
  version when Uncle Farmer starts"; Help, Check for updates).
- Map searches run in C when the optional module is built: 10-24 times faster.
- Mist World loads the new game agent (48) the next time you start it.

## 0.4.0

Faster farming, fewer key presses, and voice messages.

- HP and MP are read from the server every few seconds without pressing R.
- Bag items are used straight from the bag, with no arrow keys.
- The monster the bot picks becomes your target at once, and only one the game's own target keys
  would take.
- Every hour the log says how much contribution that hour brought.
- Voice messages in Chat (Ctrl+T): play and record them for Team, Gang and private chats.
- The leader command, cable cars and airships, and settings that keep their values.
- Faster route finding, safer saving, one copy of Uncle Farmer at a time, Roman Urdu.

## 0.1 to 0.3

The first releases built what Uncle Farmer is: plans and scripts, travel across all 375 maps with
cable cars and airships, smart potions, the bag manager, pets and beasts, talent combos, survival
(toolbox repairs, self-heals, buffs and dispels), the walking assistant, quick phrases and team
navigation, several games at once, private messages, the Chat window, game language packs, the
daily stop before the drop time resets, results, and a full set of tests and checks.
