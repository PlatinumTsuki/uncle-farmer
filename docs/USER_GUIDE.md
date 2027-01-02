# Uncle Farmer User Guide

Welcome to Uncle Farmer!

Uncle Farmer is a farming bot for Mist World. It helps your character travel to farming areas, fight monsters, manage supplies, and take care of routine tasks while you focus on something else.

Uncle Farmer uses NVDA as the game's default speech system. Important events and information are spoken through NVDA, and the program is designed to work with a screen reader. The box **Speak important events with NVDA** (Settings, Speech and language) is about what a bot reports while it runs; the answers to what you do yourself (Pause, Stop, Mute, "Select a game first") are always spoken.


## Table of Contents

- [What Uncle Farmer Does](#what-uncle-farmer-does)
- [Installing Uncle Farmer](#installing-uncle-farmer)
- [The Main Window](#the-main-window)
- [Plans](#plans)
- [The Farming Day](#the-farming-day)
- [Your Character](#your-character)
- [The Bag](#the-bag)
- [Fighting and Staying Alive](#fighting-and-staying-alive)
- [Tools](#tools)
- [Shard Prices](#shard-prices)
- [Shops and the Shard Market by Index](#shops-and-the-shard-market-by-index)
- [Every Other Menu](#every-other-menu)
- [Dungeons](#dungeons)
- [Walking](#walking)
- [Several Games at Once](#several-games-at-once)
- [Schedules](#schedules)
- [Results](#results)
- [The Game's Own Voice](#the-games-own-voice)
- [Quick Phrases and Teammates](#quick-phrases-and-teammates)
- [Chat](#chat)
- [Private Messages](#private-messages)
- [Updates](#updates)
- [The Game in Another Language](#the-game-in-another-language)
- [Contact](#contact)
- [Things to Know](#things-to-know)


## What Uncle Farmer Does

Uncle Farmer can:

- Travel to a farming map and fight monsters.
- Use potions when your character's HP gets low.
- Stop automatically when a rule you set is reached, such as a time limit, kill count, or low supply of potions.
- Read information directly from the game, including character positions, HP, your bag, and nearby monsters.
- Continue working while the game is in the background.

It does not require additional drivers or a virtual machine.

## Installing Uncle Farmer

Follow these steps to get started:

1. Extract the downloaded folder wherever you like, such as your Documents folder. Keep all the files and folders together. (Started from a temporary folder that holds all its files, Uncle Farmer says so in a message and closes; if you had already used it from there, copy its `settings.json` file and its `profiles`, `plans` and `scripts` folders into the new folder. Started from a folder it can't write in, it says so in a message before anything else, then goes on. Started straight from inside the zip in Windows Explorer, only the program itself is unpacked, and Windows shows its own error about a missing file such as `python314.dll` instead: extract the whole zip first.)
2. Run `UncleFarmer.exe`. The first time you start it, Uncle Farmer offers to open Settings.
   (`bootstrap.exe` beside it installs updates and starts Uncle Farmer again afterwards; you don't need to start it yourself.)
3. Open the **Game** tab in Settings. Select your Mist World folder (the one containing `mw.exe`), or start the game first and press **Find the running game** (with two games open, it offers the one that already has the agent).
4. Press **Install**.
5. Restart Mist World.

That's it! Uncle Farmer is ready to use.

### About the game agent

Uncle Farmer installs an agent by adding one line to the game's `mw.exe.vmoptions` file. Before changing the file, it saves a backup named:

`mw.exe.vmoptions.bak-unclefarmer`

To remove the agent, use **Remove** in the same place in Settings. This removes the added line.

**Install** and **Remove** change the game's settings at once: pressing Cancel in Settings afterwards doesn't undo them (the game folder you installed in is kept). If the file is read-only or another program has it open, the message names the file. They wait until no bot is running (Stop every bot first), because the open games close when the agent is installed again.

If you move the Uncle Farmer folder to another location, install the agent again so the game can find it.

**Install** refuses when the agent file is missing from Uncle Farmer's agent folder (the button is greyed out and the status says so): a game settings line that points at a file that isn't there stops the game from starting at all. If the game's settings still load an agent that is no longer there, Uncle Farmer offers to remove that line when it starts.

### When the agent needs to be installed again

Sometimes the agent needs to be reinstalled. Uncle Farmer checks for this when it starts and explains why it needs attention.

For example:

- Another tool removed the agent's entry from the game's settings.
- The game is loading an agent from another Uncle Farmer installation, such as an older copy.
- The game was already open and started without the current version of the agent.

When this happens, Uncle Farmer offers to reinstall it.

- Press **OK** to close the open Mist World windows and reinstall the agent. Only the games running from the game folder in Settings are concerned: a game of another copy of Mist World is left open. A game that can't be asked to close itself (it has no agent yet, or doesn't answer within 3 seconds) is ended at once. After that, start the game again. The game only loads the agent when it starts.
- Press **Cancel** to leave everything as it is.

If you press **Install** in Settings while a game is open, Uncle Farmer offers the same process.

When you press **Start** (or a tool) and no game can be used while a Mist World is running without the agent, Uncle Farmer says so, and what to do: close the game and open it again, or install the agent first (File, Settings, Install). For a game that has only just been opened it says the game is still starting. Nothing is installed by itself.

## The Main Window

The main window has three tabs. You can switch between them using these keyboard shortcuts:

- **Ctrl+1 — Bot**
- **Ctrl+2 — Plans**
- **Ctrl+3 — Log**

### Bot tab

This is where you control your farming runs. It shows:

- Your open game windows.
- The plan selected for the character.
- The **Start** and **Stop** buttons.
- Live information about what the bot is doing and where it is.
- Your character's HP and MP.
- Your pet's HP and MP.
- Nearby players and their distance from you, measured in steps.
- Your bag contents, drop time, and kill count for the current run.

Each game in the Games list has its own menu. Select the game and press the **Applications** key or **Shift+F10**, or right-click it. The menu has three submenus and one command:

- **Tools:** Gem Maker, Gem Breaker, Potion Maker, Craft equipment, Equipment Enhancer, Daily chores, Gathering, Dungeons, Sell the collection now, Sell shards now, Clean the bag now, Store items now, Restock now, and Update shard prices.
- **Character:** Settings, Bag and supplies, Scan now, Another character, Export character settings, and Import character settings. Fighting, pets, equipment choices and other character preferences stay inside their existing settings windows.
- **Run:** Start, Stop, Pause or go on, Stop every bot, Walk to a dungeon or map, Schedules, Autopilot, Character chain, Disabled items, Results, and Speak the results.
- **Force-close this game:** the last entry. It ends the game's program, for a game that no longer answers, after the same question as **Delete** in the list. It is also in the **Game** menu of the menu bar.

Use the arrow keys to open a submenu, **Enter** to choose an action, and **Escape** to close it. The existing shortcuts, including **F5**, **F6**, **Ctrl+P** and **Ctrl+B**, also work without opening the menu. An entry that can't be used right now, such as a tool while that game's bot is running, is greyed out. Chat and private messages remain under **Messages** in the menu bar; mute and unmute remain under **Game**.

**Closing a game that no longer answers.** In the Games list, **Delete** asks "Are you sure you want to close this game by force?" (the answer is No unless you choose Yes), and **Shift+Delete** closes the selected game at once, without asking: it is a deliberate chord, and it says what it did. The menu entry **Force-close this game** (in the game's menu and in **Game**) asks the same question as Delete, because a menu entry is easy to choose by a slip; the answer is No unless you choose Yes. All three end the game's program, as Task Manager's End task would. When it is done, Uncle Farmer says "Game closed by force" and the character's name, then "Stopping" if a bot was running in that game. That bot is stopped and is not opened again by itself, and its place is not kept for a later start. A character chain or an arnebia transfer that was using the game ends and says so, and a scheduled run is written down in the schedule's history as stopped. The other games are not touched. If the game can't be closed, a message says so and its bot keeps running. A key held down closes one game only, and a second press while the game is being closed does nothing. With no game selected, the keys say so.

### Plans tab

This tab contains your plans and scripts. Select one to see a summary of what it does.

The **New plan** and **New script** buttons are on this tab. Everything else you can do with the selected plan or script is in its menu (**Applications** key, **Shift+F10**, or right-click): Run selected, Edit, Duplicate, Export, Delete, New plan, New script, Import, and Set as favorite 1, 2 or 3 (see below). You can also press **Enter** to edit it and **Delete** to delete it, as in every list (see "Editing lists"). Before deleting a plan or a script, Uncle Farmer checks what still names it: schedules, the character chain, a character's Autopilot day, and the Before farming and After farming lists. If something does, the question lists it in groups (what will be disabled, what stays as it is, and the scripts that name a keyboard profile and can't be disabled), and the answer is No unless you choose Yes. Deleting it is still your choice, but nothing is left to fail in the night: what named it is **disabled, not deleted**. Every other detail of a disabled schedule, chain row, Autopilot day or list step stays as it was, so that making a plan or script of the same name again, or choosing another one, repairs it. When the deletion is done, a box tells you what was disabled ("Deleted plan Night. Disabled, not deleted: 2 schedules, 1 character chain row. Run, Disabled items lists them."), and the log keeps one line for each. Saving a plan or a script under a new name makes what names the old name **follow** the new one: the schedules, the character chain rows, the Autopilot days and the steps of the Before farming and After farming lists change from the old name to the new one, in place, with everything else as it was (what you had turned off stays off). One message says what followed (there is nothing to answer; the new name is already saved). Only changing the case of the name (night to Night) changes nothing.

**Favorites.** Three plans or scripts can be kept for one key each: highlight one in the Plans list, open its menu and choose **Set as favorite 1**, **2** or **3**. **Run → Start favorite 1** (2, 3) then shows it on the Bot tab and starts it on the selected game, as **Start** does; the menu entry names it. These entries have no key until you give them one in **File → Keyboard shortcuts**, where they can also work inside the game. A favorite follows its plan or script when you rename it; a deleted one is said to be gone until a plan or script of that name is there again.

### Disabled items: what a deleted plan, script or keyboard profile leaves

**Run → Disabled items** lists what was disabled because the plan, script or keyboard profile it named was deleted (from the Plans tab, or from the Keyboard Manager, which also disables what named a profile that another scope or another class stops sharing). Each line is one sentence: what it is, what it named, whether that is there again, and where to repair it. For example: "Disabled: the schedule of Hero, every day at 06:30 - plan Night was deleted. Repair it in Run, Schedules." Uncle Farmer also reminds you how many items are disabled when it starts.

What **disabled** means for each:

- **A schedule** is turned off, with its time, days and history kept. Its history says "disabled" and, later, "enabled again".
- **A row of the character chain** is left out for the day, before the chain changes the game's character for it (so no character is logged out for nothing), and the chain says so.
- **An Autopilot day** that runs its plan between the Before farming and After farming lists is disabled: its daily start is off, the chain leaves it out, and the Autopilot window starts on "choose a plan" instead of putting another one in its place. A day written out as a script keeps running, because that script carries its own copy of the plan: nothing is disabled for it.
- **A step of a Before farming or After farming list** is turned off (its Enabled box), with its delay kept. If it was set to stop the run when it fails (its Must succeed box), it stops doing so: the run goes on without it. The question before deleting, the box afterwards and the list all say so.
- **A script that names a keyboard profile** (`keyboard_profile Mounts`) is your own text: it is never changed. It stops at that line, as it always did, and is named in the box and in the list.

Then:

- **Make it again.** A plan, script or keyboard profile made again with exactly the same name enables again, by itself and saying so, what its deletion had disabled (never something you had turned off yourself). A schedule that is on again counts from that moment: what came round while it was off is not made up. A "once" schedule whose day has passed stays disabled and is listed with that reason (Uncle Farmer says so once, not at every look). A name in another case is not the same name: the list says "A plan called night exists." and leaves the item disabled.
- **Enable again** in the list does the same for the selected item, when what it named is there. **Choose another** points it at a plan, script or keyboard profile that is there and enables it. **Open where it is set** opens the schedules, the character chain, Autopilot, the character's settings or the script, so you can repair it there. **Keep disabled** lets go of the pointer and leaves it off (it asks first, because nothing will remind you of what was deleted); a chain row and an Autopilot day have no switch of their own, so they can't be kept disabled (the button is greyed out): change or remove the row in the chain, and for a day choose something else for it to farm in Autopilot. **Enter** enables the selected item again and **Delete** keeps it disabled, as in every list (see "Editing lists"); the list's menu (**Applications** key or **Shift+F10**) holds all four actions. A key that can't be used on the selected item says so ("Keep disabled can't be used now.").
- **Edit it.** Choosing another action in a disabled schedule or step (or another plan in an Autopilot day or chain row) repairs it, and the **Turned on** or **Enabled** box is ticked for you (you can untick it). Changing only its time or delay keeps it disabled and still listed.
- **A second group** lists what is still on and names something that isn't there, left by an older version or by something deleted by hand: "Not disabled: the schedule of Hero, every day at 06:30 names plan Night, which doesn't exist." Nothing is changed for those; you can choose another for them.

A run that is already going keeps what it started with: it finishes its plan, but its After farming list, read when it started, may still fail at the end to open a script that was deleted meanwhile.

### Log tab

The Log tab shows what the bot has been doing. You can choose to see everything or only important events. To copy part of the log, select it and choose **Copy selection** from the log's menu (**Applications** key or right-click).

### Menus

The menu bar has these menus:

- **File:** Settings, Keyboard shortcuts, the log and results folders, and Exit.
- **View:** The three tabs.
- **Game:** Mute and unmute this game or every game, select the next or the previous game, speak the selected game's status, bring it to the front, Force-close this game, and Open another game window.
- **Messages:** Private messages, Chat, and Let everyone get replies again.
- **Plans:** New plan, New script, Edit, Duplicate, Delete, and the **Import or export plans** submenu.
- **Help:** The quick guide, this user guide, keyboard shortcuts, the game and script guides, script commands, commands for trusted players, Check for updates, contact, the Telegram group, and About.

Entries that can't be used right now are greyed out. For example, Start is greyed out while the selected game's bot is running (except for a script whose first line is `login <character>`, which runs in that character's game), and Duplicate needs a plan, not a script, to be selected.

**Tools**, **Character** and **Run** are in the selected game's context menu instead of the menu bar. References to these menu names elsewhere in this guide mean those submenus.

### Help and keyboard shortcuts

The **Help** menu provides two useful options:

- **Quick guide (F1):** Explains how to use Uncle Farmer step by step.
- **Keyboard shortcuts:** Lists the available keyboard commands.

### Editing lists

Every list you edit answers to the same keys, in every window: the plans and scripts, a plan's farming spots, the Before and After farming actions, the schedules, the character chain, the disabled items, the supplies and the bag's sort lists, the Sound Silencer, the gathering, daily chores and craft equipment lists, the chat filters, the Keyboard Manager's bindings, the market's items, the keys the bot presses and the keyboard shortcuts.

- **Enter** (or a double click) does the list's main action: edit the selected entry, or whatever the list is for (the Sound Silencer moves a sound to its other list, the market searches for the item, the places of the gathering window rename the place, the disabled items enable the item again).
- **Delete** removes the selected entry (in the disabled items, it keeps the item disabled). It asks first where the removal is saved at once (plans and scripts, schedules, the market's My list); the other lists are a draft until you save the window.
- **F2** renames, where an entry can be renamed.
- **Ctrl+N** adds an entry.
- **Alt+Up** and **Alt+Down** move the selected entry up or down. In the bag's sort lists and the Sound Silencer, **Alt+Left** and **Alt+Right** move it to the list beside it.
- **Ctrl+Space** turns the selected entry on or off, in the lists whose entries have that choice. A plain Space types into the list's own search, and ticks the box of a list of check boxes.
- The **Applications** key or **Shift+F10** opens a menu with every action of the list, each with its key beside it. Actions that can't be used right now are greyed out.

When you press a key that the list has, but that can't be used now (an empty list, nothing selected, the first entry for Alt+Up), Uncle Farmer says so, for example "Move up can't be used now.", and nothing changes. When a removal, a move or a switch is done, it is said aloud too: "Removed: ...", "Moved to place 2 of 4: ...", "Turned off: ...". Enter on a list that has nothing to edit, or with nothing selected, is left to the window as it always was (in most windows it presses Save). Every button stays where it was: the keys and the menu are in addition to them. The keys of the main window's menus, such as Ctrl+N for a new plan, are unchanged: you can change them in **File, Keyboard shortcuts**.

### Starting and stopping the bot

The **Pause** key starts or stops the bot from anywhere, even while you are playing. Its key, like every other, can be changed (see "Keyboard shortcuts").

If you want to temporarily take control without ending the current run, use the **Pause** button on the Bot tab or press **F6**.

When paused, the bot releases all keys it is holding. You can then use Shift, Ctrl, and Alt normally in the game.

To continue the run, press **F6** again or use the same button, now labeled **Go on**. The bot continues from where it paused.

### Alerts when you aren't watching

**File, Settings, Alerts** has boxes for when you are away from the game, all off by default. The sounds come from Uncle Farmer, so a muted game changes nothing.

- **Remind me that a run is paused**, every so many minutes (5 by default): a short sound and "Hero is still paused". Only for a pause you asked for (the **Pause** button or key, or a private message), not for a wait for the server or for the drop time.
- **Play an alarm sound** and **Show a Windows notification**, each on its own, when something goes wrong: a run ending on an error, a lost game or a stop nobody asked for (no potions left, HP too low, stuck, and so on), and a scheduled run that was missed, skipped or couldn't start. A run that ends as it should rings nothing: its plan, **Stop**, the daily stop, the drop time used up, a player's call (a `come` that can't get to the player does ring). It still rings when something else failed, such as a step of the **After farming** list. Several at once make one sound.

The Windows notification also needs Windows to allow notifications for Uncle Farmer.

### Understanding the kill count

Uncle Farmer uses the game's own kill count.

A monster counts as a kill if one of your hits contributed to its death. This includes monsters killed by your area skills and monsters that another player finishes after you have hit them.

### Hourly farming report

While farming, Uncle Farmer reports once an hour how it spent its time.

The report breaks the time down into activities such as:

- Searching for monsters.
- Walking toward monsters.
- Selecting targets.
- Fighting.
- Resting.
- Travelling to town.

This can help you understand why a farming spot is producing fewer kills than expected. For example, a lot of searching combined with few kills may mean the area is crowded or the movement setting is not suitable for that map.

### Logs and troubleshooting files

Uncle Farmer saves its activity logs in the program's `logs` folder. Each character has its own log, `logs/chars/<server>/<class>/<character ID>/<name>.log`; what is not about one character goes to a log file for each day. When a character's file can't be written, its lines go to the day's log instead.

If a run crashes, its error details are saved at the end of that character's log (look for the `ERROR` line). A crash that has no character log to go to, or whose log can't be written, is saved in `errors.log` in the `logs` folder. Send both when you report a crash.

You can control how much information is written to the log files and how large they can grow in **Settings, Logging**. When a file reaches the size limit, it is kept as `name.1`, the older ones move up, and the oldest of those is removed (this is how a character's log is cut down: it holds many days, up to the limit). The log files of past days, and the folders of characters you no longer play, are not removed by Uncle Farmer: delete the ones you no longer need from the `logs` folder yourself.

When something goes wrong in a part that is only a convenience (reading a map, scanning a character, saving a note) and Uncle Farmer carries on without it, the day's log (at the default log level, or a more detailed one) gets one line for each kind of failure: "carried on after ... failed", with where it happened and what the error was. A report sent to the developers then shows these too.

The Log tab always displays the current run's messages, regardless of your file logging settings.

Uncle Farmer also keeps these files to help diagnose startup, shutdown and update problems:

- `bootup.log` records each startup. It shows the settings, language, window, hotkeys, update check, and agent startup steps. Each step is marked as started and then done or failed, with an error when something goes wrong. The final line says whether startup completed successfully or which step failed.
- `app/teardown.log` records each shutdown. It tracks the bot shutdown process, message and chat readers, hotkeys, and timer. If a bot does not stop within five seconds, that is recorded too.
- `updater/updater.log` records each update.

These files can help identify why Uncle Farmer refuses to open, gets stuck while closing, or fails to update.

The character's file is created when the game reports the character’s identity. If the game's server or the character's class can't be read, the lines go to the day's log instead.

The startup, shutdown and update logs are always written, regardless of the Logging settings. Like `errors.log`, they follow the same log rotation rules. A past version wrote `teardown.log` and `update.log` straight in the `logs` folder; those files are no longer written.

### The game's numbers the bot has seen

The game names everything by a number: each item, monster, skill and talent. Uncle Farmer is moving to these numbers, which don't change with the game's language, instead of the names. The game keeps no list of them, so the bot notes the ones it sees while it works in `profiles\_learned_ids.json`: an item's number and English name (a shop's also gives its price and description), a monster's number, name, maps and most HP, and skill, profession and talent numbers with their class.

Nothing about you is in it: no character, no player, no pet's name, no chat, no position. It stays on your PC; nothing is sent. If you send it to the developers (in a GitHub issue or the players' group, for example), its numbers go into the table that comes with the bot, so every player's bot knows them.

### The NPCs the bot has talked to

An NPC's name depends on the game's language pack, its place and its menu's service number don't. Each time the bot talks to an NPC, which it still finds by its name, it notes in `profiles\_learned_npc_checks.json` whether the place and the number would have given the same one: the NPC, its map and cell, the numbers, the game's language and the server. No player, no character and no menu text is in it, and nothing is sent. Sent to the developers, it shows where the names can be done without.

## Plans

A plan tells Uncle Farmer where to farm, when to stop, and where to go when the run ends. These three parts each have their own tab.

### Where to farm

Choose one or more farming spots. Each spot defines the map, movement style, and which monsters to target.

Press **Add** to add a spot. To change a spot, select it and press **Enter**, or open its menu (**Applications** key, **Shift+F10**, or right-click) for **Edit**, **Move up**, **Move down**, and **Remove**. **Delete** also removes it, Alt+Up and Alt+Down move it, and Ctrl+N adds a spot (see "Editing lists").

With one spot, Uncle Farmer stays there until the plan stops.

With several spots, it can either go around them in order repeatedly or visit each one once. Each spot has its own duration, which tells the bot how long to stay before moving to the next one.

**Sharing the day's drop time between spots**

A spot's time limit counts the minutes of the clock from when the spot began, so a restart starts it again from nothing. To split the day between two maps, for example three hours on Underwater World and the rest on Margit Rainforest, tick **A share of the day's drop time (kept across restarts)** on the first spot's **Farming** tab and set **Minutes of drop time on this spot** to 180.

The game gives every character 7 hours of drop time a day, and the share is counted on that clock: the first spot farms until the day's drop time left is down to 4 hours, and the next spot gets the rest. If the bot restarts after two hours, the first spot only farms its last hour, and a run started when the share is already used up goes straight to the next spot, saying "not farming ... is already true". With several shares they follow each other in order. A plan with shares goes through its spots once, in order, whatever **With more than one spot** says: going round again would find every share used up.

With a single spot, nothing changes. A spot on a dungeon spends no drop time, so a share set on it takes nothing from the other spots' time. The plan still goes through its spots once, as with any share.

**Movement**

You can choose between wandering randomly and following a patrol loop.

The short patrol loop is the quickest route that still passes within 40 steps of nearly every spot. It is especially useful in maze-like areas, such as Turkey Cave.

When following any patrol loop, the bot only goes after monsters that are within 40 walking steps. It leaves other monsters alone until the patrol brings it close to them.

**My own points, in order, round and round** goes round points you choose, up to 10. Stand where you want a point in the game and press **Add where I stand**; the points are in the **Patrol points** box as `x,y`, separated by semicolons, and can be typed there too. The bot goes to each one in turn, fighting what comes near on the way, then starts again from the first.

**No-go circles**

On the same tab, **No-go circles** keep the bot out of parts of the map: no monster inside one is looked for, and the patrol never heads into one. A monster that attacks your character from inside is still fought. Stand at the middle of the part to keep out of, set **Radius of a new circle** and press **Add a circle around me**, or type the circles as `x,y,radius`, separated by semicolons.

**Area around me**, **Add where I stand** and **Add a circle around me** read where the character stands, so they work only while it is on the spot's own map. On another map the editor says where the character is and changes nothing. Opening a spot whose map has no monster zones keeps that map selected; a map this version doesn't know is left unselected, and OK asks you to choose one.

**Zones**

On the Monsters tab, **Stay away from elite zones** keeps the bot out of the parts of the map where elites live, and **Always stay away from boss zones** out of the part where its boss may appear. Without the second box, the bot farms that part while no boss is around (see "Avoiding field bosses").

### When to stop

You can set conditions that tell Uncle Farmer when to end a farming run. These include:

- A time limit.
- A specific clock time.
- A kill count.
- An item running low.

Some conditions are handled automatically, through the daily stop time (**File → Settings → Farming day**, the same for every character) and through your character settings. These include:

- The daily stop time.
- The game's drop time running out.
- The next level coming close, if you ask for it.
- Your bag becoming full.
- Reaching the last death you allow.
- Your gear breaking.
- Using up your last potion.

You can configure these character-related conditions in the character settings. A plan can also save its own amount of drop time, or stop before the next level, instead of the character's setting.

### Where to end

Choose where Uncle Farmer should take your character after the run ends. The available choices include:

- **Where the run started:** This is the default. If monsters spawn at the starting location, the bot chooses the nearest map without monsters instead, unless **End on a map without monsters when the run began in a dungeon, at an unread place or where monsters spawn** (Character → Advanced → Travel) is unticked: then it stays where it is and says so. That box never changes an ending you chose yourself, such as **The nearest map without monsters**. To get to a map without monsters (whether you chose that ending or the bot fell back on it, except when the way back to the start failed: then it walks, without the hearthstone), the bot uses the hearthstone when it has one and **To end on a map without monsters, go home with the hearthstone first** (Character → Travel and pets, off by default) is ticked; unticked, or without a hearthstone, it walks there. (Since this box became off by default, it is also unticked once in the settings saved before: tick it again if you want the hearthstone there.) The hearthstone ending **Home** doesn't depend on that box.
- **A place you choose:** You can select a specific destination, choose **Where I stand now**, or choose a city square.
- **Home:** Use your hearthstone to return home.
- **The nearest map without monsters:** The bot finds a nearby map where monsters do not spawn.
- **Where it is:** The bot stays at its current location.

Every completed run follows the selected ending destination.

A job from the Tools menu that didn't move your character (**Clean the bag now**, say) leaves it where it is when its ending place is where it started: no walk and no Hearthstone, even among monsters. An ending place you chose (a map, a safe spot or the Hearthstone) is still gone to, and farming ends as before.

### Plans from older versions

Plans created with older versions of Uncle Farmer are converted automatically when opened in the new plan format.

For older plans, the duration of a single farming step becomes the plan's time limit. The plan is also set to return to the location where the run started.

## The farming day

Mist World's drop time resets at **00:00 GMT**, which is **05:00 in Pakistan**.

If you keep farming after the reset, you start using the next day's drop time. To prevent this, Uncle Farmer has a daily stopping time based on your computer's clock.

Every farming run stops at that time, regardless of the plan's settings or what the bot is currently doing. It then takes your character to the destination selected in the plan.

The stop is not lost when it comes during a trip, a sale, a restock, the secret room or a step of the **Before farming** list: the step ends, and the run ends instead of farming on past the reset. Once the run is ending, the stop cuts nothing short, so a sale in the **After farming** list finishes. A step of that list that farms is held to the day's window.

Uncle Farmer will not start another farming run between the daily stopping time and the game's drop-time reset, unless it also has dungeons to do (see below).

Only killing monsters on public maps spends the drop time: dungeons, gathering and the tools don't. So the daily stopping time is only for runs that farm public maps (a plan, or a script with a `farm` line). The Dungeons tool, a script that only runs dungeons or gathers, and the Tools menu run at any hour, also right before the reset. Inside a dungeon, the daily stop waits until the game moves your character out. A farming spot or `farm` line on a dungeon (the experience caves, and the dungeons Uncle Farmer is sure of) is held to neither the drop time nor the daily stopping time. The secret room does spend drop time: such a farm makes no share trip and no practice there past either limit, and a visit under way ends at the stopping time.

**Dungeons once the day's farming is over.** A run that has dungeons to do as well as public farming (a `dungeon` line or step in a plan, script, Autopilot day or Before or After farming list, or a farm on a dungeon) is not refused or ended for the drop time or for the daily stopping time. Uncle Farmer says once that the public farming is skipped, skips it and still does the dungeons. The same happens when the limit comes in the middle of a farm: that farm ends, your character leaves the monsters, and the run goes on with what follows.

- The other lines and steps, such as selling or storing, are done as usual. A list step that only farms public maps is left out.
- The daily chores don't practise in the secret room, and with the drop time used up they leave the secret room alone.
- A loop (`repeat`, `while`, or a plan going round its spots) that has a public farm in it has one last turn, then the run goes on after it.
- A `follow` line spends drop time, so the limit ends the script there, as before.
- The run farms no public map again, even after the reset, also when it is carried on after its game was lost. A run whose dungeons take it past the reset farms no public map after them either.
- The other reasons to stop (the next level, a full bag, deaths, potions, broken gear, your own stop rules) still end the whole run. Out of potions with practice in the secret room ticked, the stopping time ends the practice and the run, without going on to the dungeons.
- A stop that leaves the character to you (`come`, `home`, HP staying low, a map too hard to farm) goes into no dungeon, also one in a script's `on_stop`.
- After the daily stopping time a character chain still starts only its gathering rows, and so it does after a row whose dungeons took it past the reset.

A run with no dungeon to do ends as before.

You can change this time in **File → Settings → Farming day**.

By default, the daily stopping time is set to 10 minutes before the drop-time reset. In Pakistan, that means **04:50**. This gives your character some time to leave the farming area before the reset.

**Sleep:** while a run, a character chain, an arnebia transfer or a wait is going on, while a lost run waits to carry on, and while a schedule has a time ahead of it, Uncle Farmer asks Windows not to put the computer to sleep. The screen can still turn off, and you can still put the computer to sleep yourself. Once nothing is left, Windows sleeps as usual. To turn this off, untick **Keep the computer awake while the bot works or a schedule waits** in **File → Settings → Farming day**.

### Autopilot: the whole day in one window

**Run → Autopilot: the whole day** (Ctrl+Shift+A) shows the logged-in character's day together:

1. the **Before farming** list (for example the day's chores, a cave, restocking), top to bottom;
2. the farming, until the plan ends or the daily stopping time;
3. the **After farming** list (for example selling shards, storing items, the Gem Maker), when the farming ended by itself.

The two lists are the same ones as **Character settings → Triggers**: change them in either place. Three choices decide how the day goes:

- **Farm with:** the character's plan (chosen under **Plan**), or the best map for the character's level. The best map is chosen when the day starts, from field maps whose monsters are 9 levels below to 5 above the character, so it follows the character as it levels up. Uncle Farmer only knows the monster levels of a few fields (from about level 25 to 95); for a character below or above them it stops and says "no farming map fits level N", and you choose a plan instead.
- **Run the day as:** the Triggers lists around the farming, or one script of the day. The script is written from the lists and the farming the first time; after that it is yours to read, change or schedule from the Plans tab, and **Write the script of the day now** writes it again from the window. Steps that farm a public map are left out of its After part, since the day's farming may be over by then; dungeon steps stay, as a dungeon spends no drop time, and the day still ends where your plan says. A keyboard profile step is written as the `keyboard_profile` command, and the window's lists can add and change keyboard profile steps like the Triggers tab does. A script of the day written by an older version with such a step (which it wrote in a form no script accepts) is put right when you start the day; the rest of your script is left as it is.
- **Start:** only when you press **Start the day**, or every day at the time you write (HH:MM, this computer's clock). The daily start is an ordinary schedule in **Run → Schedules**; choosing "Only when I press Start" again takes it away.

**Save** keeps the choices; **Start the day** saves them and starts the day on that character's game now.

If the plan the day farms with was deleted (and the day isn't a script already written), the day is disabled (see **Run → Disabled items**): the window opens with a note saying so and the **Plan** list starting on "(choose a plan: ... was deleted)", never on another plan chosen for you. **Save** needs a plan (or the best map) and then repairs the day, including its daily start. A day whose plan simply isn't there (nothing was marked: an older version left it, or the plan was deleted by hand) is treated the same way: the note says the plan "doesn't exist" and the list starts on "(choose a plan: ... doesn't exist)".

### Character chain: several characters in one game

**Run → Character chain** (Ctrl+Shift+C) lists characters that run one after the other in the same game,
in order. For each one you choose what it does: one of your plans, or its Autopilot day (its Before
farming list, its farming and its After farming list, as Run, Autopilot has it), or **Gathering**.
A Gathering row uses that character's **Tools → Gathering** settings and learned profession. It can run
after the daily farming cutoff and does not repeat based on spare drop time. Only characters whose
account the bot knows can be added: log in to each one once by hand. Characters can be on the same account
or on different ones. The game lets an account in only once on each server, so before it logs a character
in, the chain looks: while that character is in another game, or another character of its account is on
that server, the chain waits and says why, up to 15 minutes; then it puts that character at the end of
the chain for one more try and goes on with the others. If the account is still in use after that second
wait, the character is left out of this chain (the saved chain keeps its order). The same happens when a
character's game was lost and its run couldn't carry on for that reason: the chain then opens another game
for the next character. A character whose game was lost, and whose run couldn't carry on, goes on at its
new try from the place kept of its plan or script, not from its start, so what it had done (purchases,
sales) isn't done again; should the chain stop before that try, the place is forgotten. Two characters of one
account on two different servers can be in together, and don't wait for each other.

**Start the chain** works in the game selected in the Games list. The bot takes the first character not
done today (the game's day, 00:00 GMT to 00:00 GMT). When another character is in the game, it logs that
one out with the setting menu's Switch account, as a player does, and the chain's character is logged in
by itself, as for a schedule. Then its selected activity runs.

- **A run that ends by itself** (the plan done, the drop time used up, the next level, the daily stop):
  the character is done for today, and the next one comes.
- **Stop**, **Stop every bot**, or `stop` or `quit game` by private message: the whole chain stops.
- `next` by private message: this character is done for today, and the next one comes.
- **A run that fails** (an error, an account the game doesn't have): the character isn't marked, and the
  chain goes on. After two failures it is left out of this chain.
- **A row whose plan was deleted** is disabled (its line says "disabled: plan ... was deleted") and left out
  for the day **before** the chain changes the game's character for it, so nobody is logged out for nothing;
  the chain says so, and the end message names it among the characters that couldn't farm. The same goes
  for a row (or an Autopilot day) whose plan isn't there for any other reason. **Change...** (next to Add,
  and **Enter** in the list) changes what the selected character does and keeps its place in the chain: that
  repairs a disabled row. A row whose plan isn't there is shown with "(the plan doesn't exist)", and **Change...** on it starts on "(choose: ... doesn't exist)" instead of on another answer; a plan that differs only by its capital letters is found under its own name.
  A plan made again with the same name enables the row again by itself, even while the chain is going. If
  every row is disabled, the chain says so when it starts.
- **A game lost** during a run is reopened if automatic recovery is enabled. The chain waits for it.
  Gathering starts again with the character's current Vitality and saved daily Gathering progress. When
  the game isn't opened again (recovery off, three times today already, or nothing came of it), the chain
  doesn't stop: it opens another game for the next character (one it finds not answering is left open as
  it is). A game you force-close yourself still ends the chain, and so does **Stop**.
- **A character done with more than 10 minutes of drop time left** (its plan ended early: its own time or
  kill limit) is done again once all the others are, at most twice a day. A character stopped for
  safety (too many deaths, out of potions, broken gear) is done for the day, whatever drop time it has
  left: it isn't sent back to the place that went wrong.
- **A character stopped so you can take over** (**When HP stays low**, **Stop so I can take over**): it stays
  where it is and the chain ends there, so the game is yours.
- **A schedule that falls between two characters of the chain** (or between the two halves of an arnebia
  transfer) waits, like one that falls while a run goes, up to 15 minutes. **Stop every bot** also drops
  the schedules that are waiting.

**At the end of the chain**: stay logged in on the last character, or close the game. The setting
**After farming stops automatically** (close the game, shut down) doesn't apply between characters of
a chain. **Let every character run again today** clears the day's chain marks.

### A lost game, and runs that didn't finish

While a plan or a script runs, Uncle Farmer keeps note of where it is, every 20 seconds: the line it is on, the turn of each loop, how many minutes and kills the current farm has done, the run's own minutes and kills, and the script's `set` values.

**When the game is lost in the middle of a run** (it closed, crashed or froze, or the server logged the character out and logging back in failed), Uncle Farmer closes that game if it is still open, opens a new one, logs in to the same character and carries on where the run was. It says so each time. This happens at most 3 times a day of the game (00:00 GMT to 00:00 GMT) for each character; after that the run ends there. The character's account must be known: log in to it once by hand. To turn this off: **File → Settings → Farming day → When a game is lost during a run**.

A script can also ask for this itself, with its `restart_game` line: the game closes, is opened again and logged in to, and the script starts over from its first line. It has its own limit (3 a day unless the line says otherwise, never counted among the 3 above), and it needs the same setting ticked. See [the scripting guide](SCRIPTING.md#closing-the-game-and-starting-again).

If only Uncle Farmer's own link to the game went silent (a computer that stalled for a moment), it first tries a new one before closing anything. When the game answers with the same character in it, the run carries on in that game ("the game answers again"), and it counts for none of the 3. A link that goes silent again within five minutes is handled as a lost game. While it looks, **Stop** (Shift+F5) on that game, or a trusted player's `stop`, cancels that run; a run you start there yourself meanwhile takes the game over.

When someone logs in to the same account from another PC, the game puts your character out ("Account is logging in elsewhere, you have been replaced offline"). Most of the time they didn't know it was farming, so Uncle Farmer says "Hero was logged in from somewhere else: taking it back", logs it back in inside the same game and carries on. That puts the other person out. If they insist, and the character was taken three times in a row without staying ten minutes, the next tries are five minutes apart. To let someone play the character, pause or stop its run first: the bot never takes it back then. Nor does it when the account is played on the same server in another game on the same PC: the run ends there. If the server refuses the account itself (banned, the game too old, the PC's clock wrong), the run ends and says why, and the game isn't opened again.

When only the connection dropped (your internet for a few minutes, say), the game is not closed at once: Uncle Farmer logs back in inside the same game, again and again. If the server answers but the login keeps failing for 5 minutes, the game is closed and opened again. Before each try the log says what the game shows ("the game shows: ..."), and after a failed one why it failed ("logging back in didn't work: ..."). A game that came back on line by itself while the run was ending is carried on in, not closed.

**When the server restarts**, the game announces it a day or so before, in the notices menu. Uncle Farmer reads each new announcement between two fights, and says the time: "the server restarts at 06:00 (in 45 min): farming until then", again 30 and 5 minutes before. It farms until the restart. In the last 30 minutes it starts no experience card, whose bonus the restart wipes, and doesn't go into an experience dungeon.

The game also says it in the chat: the announcement an hour before, "The server will be restarted at 6:00 am UTC. Please do not perform important operations before restarting to avoid losing items." four minutes before, and "The server is about to shut down" seconds before. The bot reads those lines too (the game's own, never a player's copy of them), so it knows the time even when it never got to read the menu. In the last 5 minutes, and until the server is back, it does as the game asks: no trip to town to restock, to empty a full bag or to share arnebia in the secret room ("the server restarts at 06:00: no trip to town until it is back"; the farm goes on, and the trip is made after). A job from the Tools menu, a trigger, a schedule or a script waits where it is, fighting back if attacked, then goes on ("the server is back: selling shards goes on"): every one that moves things or money - selling, buying, storing, restocking, cleaning the bag, gathering, the daily chores, the crafting tools, breaking gems, the collection, and the script's buy, sell, withdraw, deposit, market buy and transfer. Updating shard prices, losing experience, dungeons (they have their own half hour), hunting bounties, the construction scan and every Check only don't wait. If the restart doesn't come within 10 minutes of its time, the job goes on anyway. A job already under way is never cut in half. A run started just after a restart doesn't wait for it: it can read the game, so the restart has been. A monster written off as taking no damage just before the server went away (nothing takes damage then) is fought again once it is back.

Once the server is away, announced or not, the bot says so and waits for it in the same game: a try every 10 seconds for five minutes, every minute up to half an hour, then every five minutes, for six hours at most and never past the end of the farming day. "the server is back after 12 minutes: going on" means the run carries on where it was. A server that crashed may leave your character in a world where nothing works: no hit lands, no NPC answers. When the server has answered nothing for about a minute and a half (three and a half in a dungeon), the bot logs out with the setting menu's Switch account and waits in the same way. Don't press Log in again and again meanwhile: the game hangs while it looks for the server, and keeps every key for afterwards. The wait isn't counted in the run's results, but a farm's own time limit goes on. Stop and Pause work as usual meanwhile.

If Windows says the computer has no internet, the bot says "the internet connection is down" instead of blaming the server, and "the internet connection is back" when it returns. Only Windows is asked: nothing is sent to any site. The wait, the tries and the logouts are the same. When Windows can't tell (a sign-in page, an older Windows), the words stay those about the server.

**When Uncle Farmer itself stopped under a run** (you closed it, an update restarted it, or the computer restarted), the next time it starts it shows the runs that didn't finish. They carry on where they were after 10 seconds; press **Carry on now** to start them at once, or **Don't carry on** (Escape) to forget them. A game is opened and logged in to when the character isn't in one, as a schedule does. While another character of the same account is on that server, the run waits and says who has the account, up to 15 minutes, as a schedule does; so does a run carried on after its game was lost. A run whose account was still in use after that time keeps its place, and Uncle Farmer offers it again the next time it starts, the same day of the game, unless a plan or script has been started for that character meanwhile. A run that was cut off while its After farming list was under way carries on with the steps that were left, without farming again; and "back to start" still means where the run first started, not where it was carried on. The same goes for a game lost during that list: it is opened again like any lost game. A run cut off while the `on_stop` block of its script was running (the After farming steps of Run → Autopilot's "One script of the day" are in one) carries on with what is left of that block, without running the script again and without the steps that were done; the line that was under way starts again, and the run ends the way it would have. (One exception: when the script had ended on a problem, and the game is then found frozen, the server dead or the game already gone as the end began, the script carries on from where it was, as before, and its `on_stop` runs again after it.)

A run is carried on only the same day of the game, and only with the same plan or script: one you edited since starts from its beginning. Lines such as `stop_when` and `keep_drop` count again on the way, so a time limit still counts the minutes already farmed. A run you stopped with **Stop**, one that finished, or one that ended on an error is never carried on.

Each part of a run that was carried on is saved in the results as its own run; at the end, the results said and written in the log add all the parts up.

A slow game is waited for while it starts (up to 4 minutes) instead of a second one being opened beside it; one that never shows the agent in that time is closed.

### After farming

The **Farming day** tab also lets you choose what Uncle Farmer should do after farming stops automatically.

This applies when a run ends because of the daily stopping time, the plan's time limit, exhausted drop time, a full bag, the last death allowed, or broken gear that nothing can repair.

It does not apply when you press **Stop** yourself, nor to the stop that leaves the character for you to take over (when HP stays low). It also does not apply to runs that did not involve farming, such as Gem Maker, Equipment Enhancer, Walk to, `come`, or `follow`. The runs of a character chain and of an Arnebia transfer don't use this choice either: a chain has its own **At the end of the chain** choice, and when a transfer ends this choice isn't used for it.

You can choose one of three actions:

- **Do nothing:** Leave the game running.
- **Close the game:** Close the game after farming ends.
- **Shut down the computer:** Wait until every running bot has finished and its game has closed, then shut down Windows. It also waits for a character chain or an arnebia transfer that is between two runs, and for a lost game that is being opened again. **Stop** and **Stop every bot** cancel a shutdown that is waiting ("Shutdown cancelled."), and so does choosing another action in the settings meanwhile.

When computer shutdown is selected, Uncle Farmer uses Windows' forced shutdown command:

`shutdown /s /f /t 60`

The 60-second delay gives you time to cancel the shutdown. Uncle Farmer announces the shutdown, and a window asks **Cancel the shutdown?** If you choose to cancel, Windows runs:

`shutdown /a`

## Your character

Uncle Farmer scans each character automatically. It detects the character's class, skills, keys, potions, fusion beasts, and pets.

Open **Character → Settings (Ctrl+P)** to choose how the bot handles your character. This is where you configure combat behavior, potions, fusion beasts, and pets. Key assignments and timing options are under **Advanced**.

### Skills

Open **Advanced → Skills** to see the skills found during the character scan. Each skill is listed with its assigned key and skill type.

For each skill, choose how the bot should handle it:

- **The bot decides** (default): The bot chooses when to use the skill.
- **Never:** The bot never uses the skill, assigns it to an empty key, or asks you to use it.
- **Only when HP is low:** The skill is saved for dangerous situations. This option is used for skills under the shield and defensive marks on the **Low HP** tab.
- **Whenever it's ready:** The bot uses the skill during fights as soon as its cooldown allows, before making its own skill choice. This is useful for skills the bot might otherwise leave unused, such as a stun.

The **Skills not in this list** setting controls what happens when you learn a new skill or assign a skill to a key later.

If you want the bot to use only the skills you have selected, set **Skills not in this list** to **Never**, then set the skills you want the bot to use to **The bot decides**.

### Other Advanced settings

The other tabs under **Advanced** contain more detailed options, including:

- How far the bot chases monsters while following a patrol loop.
- When the character rests.
- When defensive skills, shields, and the healing skill are used.
- Which potions and Rice Rolls the pet uses.
- How the character travels, including walking, cable cars, airships, teleport skills, travel items, and VIP travel.
- Which keys are used for dialogs, discarding items, and the Action menu.
- Whether to farm inside the danger zones (off by default), and the fusion power to leave one at and to go back at, which Polson Wetland uses too (**Fighting** tab, **Danger zones and Polson Wetland**; see [Danger zones](#danger-zones) and [Polson Wetland and its poison](#polson-wetland-and-its-poison)).
- What the bot may touch of an item you never set a rule for: with **Items with no rule: touch only what this run picked up** ticked (it is off until you tick it), Gathering sells and stores only what the run picked up - what was in the bag before it began, or came in by a purchase or from the storehouse, is left alone (see "Selling gathered items" in the Gathering section). A sale you ask for yourself is never limited.

Two of these numbers matter only when the game agent can't do the work itself, and do nothing otherwise:

- **When the agent can't read the character sheet, open it every (seconds)** (the **Other** tab): with the current agent the sheet is read without opening it, every few seconds; this time is used with an older agent, or after the agent refused, when the bot opens the sheet with its key (**Character sheet** on the **Keys** tab).
- **When the agent can't ask for HP and MP, read MP near the potion mark every (seconds)** (the **Other** tab): the same for the MP reading, with the **Own HP** key.

A third number is a fallback too, but it is used also with a working agent: **Pause between attack keys when skills can't be read, or none is ready (seconds)** (the **Fighting** tab) is the wait between two attack keys when the bot can't see its casts (an older agent, or **Choose skills from what the game says about them** unticked), and the wait, at least 0.2 seconds, when no skill is ready. When the casts are read, the cooldowns pace the attacks.

**Try every way out after this many stuck walks in a row (stop only if none works)** (the **Fighting** tab) is the number of stuck walks after which the bot tries every way out (a push in each direction, another spot, the map's exit, and the hearthstone when **Use teleport stones and the hearthstone from the bag in routes and when stuck** (Advanced, Travel) is ticked); it stops the run only when none of them gets it away.

The bot fills the keys from the game's own key settings each time it scans the character (when it logs in, every 30 minutes, and when a run starts). A key you change yourself on Advanced's **Keys** tab, and the **Attack keys when skills can't be read**, are kept: a scan leaves them as you typed them, until the game has the same key (a scan that finds it, or **Read keys from the game**), when the key follows the game again. **Read keys from the game** gives the keys it reads back to the game, which they follow again from then on; the attack keys follow the game again when you type back the keys of your first-page skills, as the **Skills** tab lists them.

**Reset the fighting settings to their defaults** (on Advanced's **Fighting** tab) puts the fighting settings back as a new character has them: the pause between attack keys, the times and casts to give up a fight, the skill pressing, the attack range, the chase, the **Target keys pick** choice (not the keys that target), each skill's use, the fight readings, and the fighting boxes of the character window. Your keys, bag, supplies, the **Danger zones and Polson Wetland** choices and everything else stay as they are. A profile keeps the values older versions saved in it, so this helps when fights have become slow: there is no need to delete the whole profile. Nothing is kept until you save.

### Exporting and importing a character's settings

**Character → Export character settings** writes a character's choices to a file, and **Import character settings** reads one into a character once you confirm. The file must be a character-settings file of Uncle Farmer: an export, a saved profile from the `profiles` folder, or a file that holds only some of a character's choices - what it names is taken as written, every choice it leaves out goes back to its default value, and the question before the import says so. (A file that names `attack_keys`, `hp_key` and `sheet_every` together, as every saved profile does, is read as a saved profile: an old default in it is brought up to date, as when a profile is loaded.) Any other file is refused, and nothing changes. When the file is the application's `settings.json`, a plan or a plan's export, the message says so, and says where a file that can be imported comes from: **Character → Export character settings** for a character, and **Import** in the menu of the Plans tab for a plan. A file saved with Notepad is read whichever way it was saved (UTF-8, with or without its byte order mark, or Unicode); a file that is not text is refused with a message that says how to save it as UTF-8, a file that is empty or is not valid JSON with a message that says so (and the line and column where the text stops making sense), and a file with objects and lists nested more than 64 levels deep, which no character's settings are, is refused as not being a character-settings file. An import replaces every choice of the character (combat, keys, potions, bag, pets, travel, restock, the team, the talents, the medals, the Before farming and After farming lists and the Autopilot's choices) but keeps what belongs to that character alone: its scan, the hearthstone place it learned, the gathering places it learned, its saved account, and the daily schedule its Autopilot made. The question before the import says both. A bot that is already running for that character keeps the choices it started with: stop it and start it again to use the imported ones.

### Copying settings from another character

**Copy from another character** (at the bottom of the character window) takes a part of another character's settings: its **Before farming** or **After farming** list, its **attack settings and skill use**, or its **team settings**. For the lists, choose how (**How, for lists and supplies**): the other character's steps are added to this character's list (each one ticked here too, the ones only here staying) or replace it; the attack settings and the team settings are always set as theirs. The attack settings are the fighting boxes of the character window and Advanced settings' fine tuning of the fight (the same ones **Reset the fighting settings** puts back), plus each skill's use; never the keys, **PK mode**, the fusion beast, the **Danger zones and Polson Wetland** choices, walking (diagonally, stuck walks), the death, low HP, corpse, boss, chest and experience card settings, or the stops (drop time, level, no kills). The team settings are those of the **Team** tab except **Team Monster Hunting**. Each skill's use is copied only between two characters of the same class: for another class the bot asks first and copies the rest of the attack settings. Nothing is kept until you save. The bag's lists are copied in **Bag and supplies** (see "Copying from another character" there).

### How the bot chooses a route

When travelling, Uncle Farmer combines walking with cable cars and airships whenever using a ride makes the journey shorter.

For example, a journey from Giant Rock City to Tulip City might go underground to reach a cable car, then continue on foot after arriving.

The bot only plans to use a transport or airship when it can actually take it. Transports and airships must be enabled, the character must have enough arnebia in the bag to pay the fare (VIP travel is free), and its level must be high enough for the ride: each airship out of a capital needs one (from 26 for Giant Rock City to Sunset City up to 86 for Holy Blood City to Dark Night City), and so do the cable cars from Giant Rock City to Tulip City (45) and to Holy Blood City (60). The rides back need none. When another ride turns the character away for its level, the bot says so and goes another way for the rest of the run.

**Saving fares.** With **Pay a fare only when it saves a long walk** (Advanced, Travel) ticked, off by default, each ride that costs arnebia counts extra walking steps: 600 for 1,000 arnebia. The bot then walks when the ride would save little, and still rides when it saves more than that, or when there is no other way. Free rides, VIP rides and rides whose price isn't known count nothing extra. A teleport stone is used up and costs about 5,000 arnebia to buy, so with the box ticked it counts as 3,000 extra steps: it is used when it saves more than that, or when there is no other way. The hearthstone is not used up and counts nothing extra.

**Leaving a cable car.** Once aboard, the bot walks up to the cabin's door on the side the car is going, and steps out as soon as the game plays the car's arrival sound, about 12 seconds after boarding ("the cable car has arrived - out through its door"). Left alone, the game puts a player out about 10 seconds later. With an older game agent that can't hear sounds, the bot tries the door once, 15 seconds after boarding; a door that still refuses, or a walk that fails, leaves it to the game as before. Airships have no door: the bot waits for the flight to land.

**Exits that take you elsewhere.** An exit that leads to another map than planned twice in one trip is left out for the rest of that trip. With **Remember exits that took me elsewhere** (Advanced, Travel) ticked, off by default, it is also written down (`profiles/_learned_doors.json`) and left out of later trips for 14 days, and the bot writes a line to report in the log. When there is no other way, the exit is taken all the same and the bot says so. It is forgotten as soon as it leads where it should again. The other way may be longer, or cost a fare or a teleport stone, when your settings allow those.

**Teleport skills.** A Mage's *Teleportation* takes the character to a city square, and an Elf's *Elven Teleportation* to the high-level lands such as Soul Burial Village or mist gods Ruins. When the character has one of these skills, the bot uses it whenever it makes the journey shorter. It costs only mana, never an item. You can switch it off in the profile: **Travel**, **Use the class's teleport skill (Mage, Elf)**.

When it teleports, the bot:

1. Walks out of the town first if it is standing in one. No skill works in a town's safe zone.
2. Deals with anything attacking it. A hit breaks the 10-second channel.
3. Gets off the fusion beast.
4. Where monsters are (one is near, or the bot stands where they spawn), casts the class's shield first: **Ice Shield** for a Mage (not Ice Barrier, which allows no skill), **Magic Shield** for an Elf. While the shield holds, damage doesn't interrupt the cast. A shield on no key is cast from the combat skills panel. Magic Shield lasts 10 seconds, as long as the cast itself, and some of that time passes before the cast starts, so the end of an Elf's cast is not covered. Where there are no monsters, the skill is cast at once, with no shield.
5. Opens the skill's menu and chooses the place from the game's list. A skill that is on a skill key is opened with that key. A skill that is on no key is opened from the backpack's combat skills panel: the bot closes any window or text box, puts the cursor on the skill's row (before it casts the shield), checks it, presses **Space**, and puts the backpack back on the panel it was on. The bot does not put the skill on a key for a trip. Behind a shield, a menu that doesn't come is asked for once more at once.

**Among monsters with no shield.** The shield may not be learned, may be set to **Never** or **Only when HP is low** in the skill choices, may still be cooling down, or the cast may be broken off all the same. The bot then doesn't cast the teleport skill from there. It compares going all the way without it with going to a map without monsters and teleporting from there, and takes the shorter; in a town or on such a map it weighs the skill again. A shop, a storehouse, a blacksmith and the other errands are chosen the same way, so a far city is not picked for a teleport that can't be cast. It says so aloud. When nothing but the skill gets there, it casts it even without its shield.

The first time, the bot learns which places this character's skill lists (the list grows with the skill's level) and remembers them. If something hits it during the channel, it fights back and tries again (behind a shield, it doesn't cast it again from there, as above). A panel the cursor can't reach, a window that won't close or a skill that opens no menu is a broken try too, and the bot says so aloud. After three broken tries it leaves the skill out of the trip and goes another way.

**Teleport stones and the hearthstone.** **Use teleport stones and the hearthstone from the bag in routes and when stuck** (Advanced, Travel) is the one box that lets the bot use them on its own. Ticked, the planned route may use them, and a walk that is stuck again and again tries the hearthstone as its very last way out (after pushing, walking elsewhere and leaving by the map's exit; never in a town, a dungeon or a wedding hall). Unticked, the bot uses neither, however stuck the character is: routes are planned without stones, and a stuck walk ends the run and says why aloud: "stuck near 12,5; the hearthstone was not used because "Use teleport stones and the hearthstone from the bag in routes and when stuck" is unticked". The bot says it as soon as it decides, and the run's end repeats it in the log. How the run then ends follows your end setting: with the usual one, **Where the run started**, the bot walks back, or to the nearest map without monsters if the way back fails, and does not use the hearthstone, so a character that can't walk out stays where it is. The box **To end on a map without monsters, go home with the hearthstone first** only matters when the run ends on a map without monsters. In a character chain that character's turn is over for the day and the chain goes on with the next one. The box is unticked unless you ticked it. If your hearthstone has another name in the bag, write it in **Hearthstone item** (Advanced, Other): the route planner uses that name too.

If those conditions are not met, the bot plans the route on foot instead.

The same rules are used when choosing the nearest shop or craftsman.

A hearthstone you asked for by name is another choice and does not depend on that box: the end "Home, with the hearthstone" of a plan, a tool or a script (`end_at hearthstone`), the `hearthstone` and `use` lines of a script, the "Go to town with the hearthstone, heal and come back" choice of **When HP stays low**, and a trusted player's `home` message. **To end on a map without monsters, go home with the hearthstone first** (Character settings, Travel and pets) is its own box too, for the ending on a map without monsters: it decides that ending whatever the run stopped on, a walk stuck for good included.

### Avoiding field bosses

Uncle Farmer recognizes field bosses by name. Its list includes Pig-Face Bat King, Man-wolf Caesar, Ice Queen Los, Cat King Carter, Pharaoh Tar, Elven King Erth, Fire Lord, Whale Monster Bigger, Monkey King, Barbarian Tyrant, Thunder Lord, Lich King, Meteor Queen Elsa, Dark Priest, Dracula, and other bosses in the same family, including their plain and Demonized forms.

The bot avoids attacking these bosses. It also avoids attacking anything within 40 steps of a recognized boss.

When a boss comes within that distance, the bot moves to the spot furthest away from it and then continues farming. Its patrol also keeps clear of the bosses it has seen in the last minute.

Some maps have a zone where their boss may appear, marked in the map data. The bot farms it like the rest of the map while no boss is around. As soon as a boss is seen, it keeps out of the zone: no monster in it is attacked, except one that attacks you, and the patrol stays out. The zone is farmed again when the game says the boss is dead, or after 5 minutes on that map without seeing the boss. A boss can appear right beside your character there, and some take half of your HP in one hit: to never farm these zones, tick **Always stay away from boss zones** in the plan's farming spot, on the Monsters tab. Dungeons and other special maps always keep out of their boss zones.

A boss that keeps coming back is left behind for a while. After three walk-offs in five minutes, or when there is nowhere further from it to go, the bot says "Death Worm (a boss) keeps coming back - leaving for central plains (1041) for 60 s". It goes out through the nearest door that is far from the boss, going round the boss rather than past it as a walk-off does, waits on the other side, then comes back to farm. If the boss is still there and it has to leave again, the wait doubles: 1 minute, then 2, 4, and at most 5. When the game tells the whole server that the boss died (its last words on the news, such as "Fire Lord: Damn... I want to vaporize the person named ..." or "Pig-Face Bat King: ..., sooner or later your blood will be my luscious drink!"), the bot says so and goes back at once. It knows the line of each field boss, from the game's own texts, even when someone else speaks it (Doctor Meow Meow for Doctor's Super Robot) or the game tells it as a story (Death Worm, Barbarian Tyrant). The game's line names no map, so a boss of the same name killed elsewhere brings it back early too; if the boss is still there, it leaves again as before. The demonized bosses of the Demon World have no such line. It never leaves a dungeon this way, and it only goes through doors to ordinary maps, roads or towns.

The bot doesn't stand idle meanwhile. On the way to the door it fights the monsters it meets, as long as none is close to a boss (ten fights or two minutes at most, then it walks straight out). On the other side it farms the map. A short wait stays within 40 steps of where it came onto the map ("farming central plains (1041) meanwhile, near where we came in"). A longer wait goes further, 0.4 steps for each second, so that the walk back stays short next to the wait (two to three minutes from the far end of a 20-minute wait): 120 steps for 5 minutes, 480 for 20, which is most maps whole ("farming central plains (1041) meanwhile, up to 480 steps from where we came in"). When the boss dies, it goes back from wherever it is. It keeps clear of the map's boss and elite zones, and only farms where it is safe:

- never in a town;
- not on a map whose monsters the map data says are stronger than both those of your farm and your level + 5 (the data knows the levels of few maps);
- never a monster with more HP than half again the most of what it fought on your farm ("leaving Wolf King alone on ...: more HP than the monsters of the farm"). A monster that attacks it is always fought.

A boss of that map that comes close is walked away from, as on the farm, but never left behind with another trip. Before anything was fought on the farm, it has nothing to judge by, and waits as before. When two doors are about as near, it takes the one to a map it may farm. A full bag, the drop time and the end of the farm (its minutes or kills) work there as on the farm, and in the results, map by map, the kills of the wait count for the map waited on.

All of this can be set on the **Bosses** tab of **Character settings** (it used to be a group at the
bottom of **Advanced → Fighting**). Its **Keeping away** group holds:

- **Keep away from bosses** and the steps to keep (40). Unticked, the bot doesn't keep away from bosses at all. Walking off, it goes round the boss rather than past it: it picks a spot on its own side of it first, and walks past it only by a wide way round, or when there is no other way.
  While it walks off from a boss, some classes use their own skills, each one only when it is on a skill key and ready, never one set to **Never** (one set to emergencies only is used at low HP): an Elf puts up Magic Shield and, once about 20 steps away, drinks a potion if she needs one, casts Invisibility and does nothing until it ends, unless the boss comes close or casts at her; a Priest uses Concentrated Will, and Divine Protection when something holds her where she stands; a Sorceress uses Undying Resolve; a Hunter selects the boss and jumps back from it with Escape once it is within 20 tiles (the game sends no skill farther), never over a wall, a door, a ledge, a danger zone or a no-go circle, nor towards another boss; an Assassin uses Shadow Steps, and Shadow Cloak once the boss strikes or a debuff lands; a Mage puts up Ice Shield. The Warrior and the Orc use nothing. Nothing is used with **smart skills** unticked. When one of these is learned but on no skill key (Invisibility, Escape, Divine Protection or Shadow Steps; the shields are named with the other heals and shields), the bot says so once a run.
- **Leave the map for a while when a boss keeps coming back** (ticked). Unticked, the bot never leaves: it keeps away from the boss on the map and farms on.
- How many times to walk away from it within 5 minutes before leaving (3). 0 leaves the map the first time a boss comes close.
- The first wait away (60 seconds), and the longest wait it doubles up to (300 seconds).
- **Fight on the way out and farm the map waited on** (ticked). Unticked, the bot only fights back what attacks it while it waits.
- **Leave demonized elites alone** (see "Demonized elites" below).

Its **While fighting a boss** group holds **Keep my distance while fighting a boss** (unticked) and the steps to keep (19, from 5 to 30). It is for a character that fights from afar; one that fights from close by is left as it is, and a run that farms, runs a dungeon or follows a player says so once at its start when the box is ticked for it (a run that only follows to heal says it for a melee class only, since a healer keeps the distance). The boss skills that hurt reach 15 yards or less, and a ranged attack reaches 20. Ticked, it applies when the bot fights a boss: a dungeon boss, or a field boss with **Keep away from bosses** unticked. It applies while following a player too, a healer only included (see "Following players"). When the boss comes more than 2 steps closer than the steps you chose, the bot moves to a spot at that distance round it (behind it or to its sides too) from which it can still shoot it, without walking past it, and fights on from there. With no such spot, it takes the furthest one it can that keeps the monster you fight in reach, or stays where it is. It stays out of your no-go circles, the demonized elites you leave alone, the danger zones and doors, and in the farming area, and never goes through a one-way door it couldn't come back through. It doesn't move while it can't walk (a stun). A boss that catches up at once three moves in a row is fought where you stand for 20 seconds, said once, and your class's shield goes up at that moment: one on a skill key that stops neither your attacks nor your walking (an Elf's Magic Shield, else Lava Armor; a Priest's Concentrated Will; a Sorceress's Undying Resolve, else Summon Spirit; a Mage's Ice Shield), never one set to **Never**, one set to emergencies only at low HP. A Hunter's Turtle Guardian stops attacks, so it isn't raised. Nothing is raised with **smart skills** unticked. In a dungeon, a boss already hurt counts only when you can see it. The time spent moving isn't counted in the fight's time limit. Steps beyond your attack's reach are cut to just inside it, and the bot says so once. Potions, heals and shields go on during the move; with **Attack while moving** ticked (in a dungeon, the Dungeons tool's own "shoot while walking"), it keeps shooting too.

Its **Telling other players** group holds:

- **Tell the Team chat of each boss seen**, and the same for the **Gang**, **International** and **Global** chats (none ticked). The bot knows a boss by its name as soon as it comes into sight (about 60 steps), so nothing has to be set for each map. Each ticked room gets one line in English, whatever the bot's language, for example "Death Worm (a boss) on Wolf Prairie at 105, 100".
- **Your own line**, to send your own words instead, in any language. Write `%boss%` where the boss's name goes, `%map%` for the map's name and `%pos%` for where it stands ("105, 100"), in capitals or not: "%boss% is up on %map% at %pos%, come help!" sends "Death Worm is up on Wolf Prairie at 105, 100, come help!". The line below it shows what the chat gets as you type. Left empty, the bot sends its own line, in English.

The bot tells of each boss once, and of one map at most every 10 minutes (a second boss on the same map within those 10 minutes isn't told). A boss that comes back is told again when the game said meanwhile that it was dead, or after 30 minutes without seeing it. The log says what was sent. A character in no gang sends nothing to the Gang chat, and the log says so, as it does when the game refuses the International chat (no international room joined). The game takes any line for the Team chat, though: without a team it goes nowhere, and nothing says so. Global is read by the whole server, other farmers included.

The game files do not tell the bot when a boss will appear. Instead, it reacts when it detects a boss nearby.

### When nothing is killed for a while

On a night nobody watches, a run can go on for hours without a kill: every monster taken by other players, a corner with nothing left, a monster the game keeps refusing. Uncle Farmer keeps an eye on that.

- After 10 minutes on the farm with no kill, it says "no kill for 10 minutes - trying another part of the map" and walks to the part of the farming area furthest from where it is.
- After another 10 minutes with still no kill, it does the same again.
- The third time, it says "no kill for 30 minutes - stopping the run" and ends the run the way a used-up drop time does: it goes where your plan says a run ends.

A farm that fights only some names (a rare monster) never stops for this: it only tries elsewhere.

On a map with a [danger zone](#danger-zones) that the bot is keeping out of (farming inside is not ticked, or nothing protects you yet, for example while the fusion power refills), each of these warnings, the one that stops the run too, is followed by "the only monsters left are in Poison Swamp" (with the zone's name) when every monster in sight that the farm could otherwise fight stands in it.

A kill starts the count again. So does a trip away from the map (town, a death, a boss left behind) or a long pause, which start the minutes again. It never applies in a dungeon, whose timer ends the visit.

You can change the 10 minutes, or turn it off, in **Advanced → Fighting**: **When nothing is killed for a while, try elsewhere, then stop**.

### Treasure chests

Now and then a treasure chest appears on a farming map, and the game announces it to the players on that map: "There's a Shining Small Chest in Margit Rainforest. Go find it and see what's inside!". The first player to open it gets what's inside, usually arnebia and a pile of shards.

When a chest comes into sight while farming, Uncle Farmer walks to it and opens it the way you would: it selects the chest, presses Enter and chooses **Open the chest**. It says "opened a chest" with the number opened so far, and the results count the chests opened.

A chest you open always gives something: arnebia, shards, items or equipment. So the bot compares the bag with what it held just before **Open the chest**, and counts the chest only when something came in. When the chest is gone and nothing came, it says "the chest gave nothing: someone else opened it, or your level is too high for this area" (a character too high in level for an area gets nothing from its chests, and the bot can't tell the two apart). When the bag can't answer, because it couldn't be read, or because what came in may be from something else (a kill, a corpse, another chest), a chest gone right after the choice counts as yours, and one found gone later isn't counted.

It finishes any fight first (unless you tick **Open a chest next to me even when attacked**, in **Advanced → Fighting**, off by default: then a chest no more than 4 steps away is opened while monsters hit you, only while your HP is at the percent you set, 70 by default, and with no boss near; one try, then the fight; potions and heals go on meanwhile), leaves a chest that is within the boss distance of a boss, and doesn't go more than 80 steps out of its way. A chest it saw in the middle of a fight and lost from sight before the fight ended is not forgotten: it goes back for it ("going back to the chest seen 40 steps away"), for up to five minutes.

The game tells the players on the map when a chest appears there, without saying where. When it does, Uncle Farmer goes looking for it: it says "a chest turned up on Margit Rainforest (5281) - looking for it (up to 5 minutes)", stops picking monsters (it still fights back anything that attacks it) and sweeps the farming area on the travel fusion beast, in lanes about 100 steps apart, nearest unseen ground first. The bot sees about 60 steps around it, three times what the radar keys reach. The search ends when the chest is found and opened, when the game says someone else opened it, when the whole area has been seen, or after the minutes you set. On a quiet map a chest can stay unopened for a quarter of an hour; on a crowded one it goes in a minute or two.

The bot hears both of the game's lines, the chest turning up and someone opening it, whether it is looking or not, so it times every chest of the map it is on (except one you open, and one that goes after the bot chose **Open the chest** and gives nothing, since it can't tell who opened it). When the last three were opened less than two minutes after they turned up on average, it stops looking on that map and says "chests on Underwater World (5361) are opened by others within 40 s on average - not looking for them here": on a map that crowded, a search never gets there first, and farming is worth more. It keeps timing them, and looks again once they stay unopened longer ("... stay unopened longer now - looking for them again"). When someone else opens the chest it is looking for, it says so and goes back to farming.

Other players race for a chest, so when it is still there after **Open the chest**, the bot chooses again at once, three times in all (with **When menus do nothing** ticked, the second and third with the arrow keys and Enter). A fight or a boss comes first, and it goes back to the chest right after. A chest that still won't open, or that the bot can't talk to, is left for 20 seconds, then tried again for as long as it is there; why it didn't open is said aloud once for that chest. When someone else gets there first, the bot just goes back to farming. The game's line that a chest was opened doesn't say which one, so a chest the bot chose **Open the chest** on in the last 20 seconds and can no longer see is still gone back to, unless what came into the bag shows it was yours.

You can turn this off in **Advanced → Fighting**: untick **Open the chests that turn up while farming**. The search for an announced chest has its own box there, **Look for a chest the game announces on the map**, with the minutes to look for it (5 by default).

### Harvesting corpses

With **Harvest the monsters we kill with the learned Draw Blood, Skinning or Cut Flesh** ticked (Character → Settings → Fighting), the bot uses that skill between fights on the fresh corpses of the monsters it killed, while your Vitality lasts. An attack comes first: the corpse it cut the walk or the harvest of is left, unless you also tick **One extra try at a corpse an attack cut off** (off by default), which takes it up once more after the fight, if it is still fresh.

### Demonized elites

Some maps have "demonized" elites (demonized Boar, demonized black bear, demonized Water Elf...), much
stronger than the monsters around them; one the same level as your character can still kill it,
depending on its gear. They aren't bosses (the demonized field bosses are kept away from as bosses).
Uncle Farmer fights them like any other monster unless you tick **Leave demonized elites alone** on
the **Bosses** tab of **Character settings**. Then it keeps away from them:

- It never picks one as a target, nor any monster within 40 steps of one: a fight there would pull
  the elite in. The log counts them among the monsters left alone.
- When one comes within 30 steps, it walks to the spot furthest from it, going round it rather than past it, and notes it once in the log (not spoken: elites are common).
- Its patrol keeps 40 steps clear of the elites it has seen in the last minute.
- One that attacks you is still fought, and so is a monster near it that attacks you, since
  standing there would be worse. The bot never leaves the map because of an elite.

### Drop time and the next level

Under **Character → Settings → Fighting**, the group **Drop time and experience** holds two reasons to end a run, each with its own number:

- **Stop when the day's drop time runs out** (on by default), with **Drop time to save (minutes)**: the run ends while that much of the day's public area drop time is still left. With 0 it uses all of it.
- **Stop before the next level** (off by default), with **Stop when the next level needs less than (experience)** (100,000 by default): for characters you keep at their level. The character sheet says how much experience the next level still needs, and Uncle Farmer reads it after every kill. Once it is under your number, it says "the next level needs only 85000 experience - going somewhere safe and stopping", leaves the monsters and ends the run. At the top level there is nothing to read, and it never stops for this.

It also checks before a run sets out, before the **Before farming** list: when the next level already needs less than your number, it says "the next level needs only ... experience - not starting to farm" and does nothing else, so it doesn't make the whole trip to the farm only to come back. The drop time is checked the same
way: when what is left is already down to what you save, it says "the drop time is nearly used up
(... min left) - not starting to farm" and stays where it is. Only a run that farms public maps is checked
for the drop time: a script that only runs dungeons starts all the same, since a dungeon spends none.

A run with dungeons to do as well as public farming doesn't end, and doesn't stay where it is, for the drop
time: it says "drop time used up: public farming is skipped, the dungeons are still done", skips the public
farming and does the rest, the Before farming list and the dungeons included. The next level still stops the
whole run. See **Dungeons once the day's farming is over** under **The farming day**.

A run that ends this way is one that ended by itself, so the **After farming** list in Character, Settings, Triggers runs next. Put **Lose experience** (the XP loser, Tools menu) there to win some experience back before the next run.

While the XP loser runs, the settings it needs for dying (no fighting back, no potions, no stop, no teleport skills) are kept out of every save of your character's file and put back when it ends, so what the character learns meanwhile is saved and these are not. In its window, each mode (**until the next level needs at least this much**, **lose this much experience on each pass**) keeps its own number. A pass is one run of the XP loser: its **Start** button, a step of a Before or After farming list, a `lose_xp` line of a script, or a day of a schedule. In the **lose** mode every pass loses the amount again, from where the character stands then (a plan run twice a day loses it twice); the **until** mode is a goal in total, so a pass that finds the next level already needs that much does nothing. A **lose** line in a Before farming list or a script, carried on after the game was lost and opened again, counts what was already lost, and never loses more than the amount.

In the XP loser window, **as much as is worth it** lets the bot decide: each death takes the same share of what is left to lose in the level (1.6% to 1.8% on the characters measured), so the last few per cent cost ever more deaths. The bot stops where a death would take less than 0.05% of the level, about 97% of it, and allows itself the deaths that takes, with a small margin. It learns the level after three deaths, and remembers it for the character until the level changes, so the next run knows its goal at once.

Inside a dungeon, leaving would lose the visit, so it never stops there: it only says, once, that the next level is close. Before going into an experience dungeon, it checks first: if the next level already needs less than your number, it doesn't go in and says so, and the day's cave is still yours to use.

A plan's **When to stop** page can set either one for that plan only, in place of the character's setting. In a script, use `keep_drop` and `keep_level`.

### When HP stays low

On the **Low HP** tab of the character settings, **When HP stays low** says what to do when HP stays
under **Low HP (%)** (30 by default) for **For (seconds)** (3 by default), whatever the potions and heal
skills did:

- **Fight on** (the default): the bot keeps fighting. If the character dies, it comes back as the
  Death settings say.
- **Stop so I can take over**: the run stops on the spot, for you to play. It doesn't go to its end place,
  doesn't run the After farming list and never closes the game or shuts the computer down. In a character
  chain it ends the chain.
- **Go to town with the hearthstone, heal and come back (while farming)**: on the farming map, the
  bot drops the fight and uses the hearthstone. In town it waits until HP is back to 90% (three
  minutes at most, drinking potions as usual), looks at the restock rules, and goes back to farm.
  A hit stops the hearthstone's cast, so a hearthstone that doesn't take the character home after
  three tries leaves it fighting on, and it isn't tried again for a minute. With no hearthstone on
  a key or in the bag, the bot says so once and fights on: add the Hearthstone to the restock rules.
  The third flee within 30 minutes ends the run in town: the map is too hard for the character for
  now. The departures for a player attacking you (below) count in the same three. This never happens
  in a dungeon (its visit can't be left), on a trip or in town.

### A player attacking you

Under **Players who attack me** (Character settings, Fighting), both boxes off by default:

- **Say when a player attacks me**: when a player, or a player's pet, hits the character or is dodged, the
  bot says "Bob is attacking you", once a minute for each attacker. A pet is named after its owner. A heal
  or a buff from someone isn't an attack. When the game shows no name, it says "a player is attacking you".
- **Go to town with the hearthstone when a player attacks me**: on the farming map, the bot leaves the
  fight and goes to town as for **When HP stays low**, heals, and goes back. These departures and the flees
  for low HP are counted together: the third of either kind within 30 minutes ends the run in town, and the
  reason it gives is that of the last one. Never in a dungeon or a wedding hall, on a trip or in town, and
  never for a teammate the bot knows of (one it follows or heals).

The bot only notices attacks while it runs; it hits nobody back.

### Settings for each character

Every character has its own settings.

When Uncle Farmer encounters a character for the first time, it creates that character's settings using information from its initial scan.

### Talents for farming

The **Talents** page of a character's settings lets the bot farm with other talents than the usual ones,
for a character that plays with another talent tree the rest of the time. Nothing changes until you tick
**Change the talents for farming**.

- **Talents to farm with:** the learned talents, from the last scan; "(on now)" marks the ones on. Tick the
  ones to farm with. The gang's talents, such as Brutal, are in the list too: the talent master switches
  them like the others, and they count in the price. One that isn't ticked is switched off.
- **Put the usual talents back when the run ends by itself in a town with a talent master:** and tick them in
  **Usual talents**.
- **Tick the talents that are on now, in both lists** fills both lists from the last scan (press **Scan now**
  on the Overview page first if the talents changed since).

Before a plan or a script that farms sets out (not a run started from Tools, such as Dungeons), the bot
reads the talents that are on, which costs nothing. When they aren't the ones ticked, it goes to the nearest talent master, there and back to the first farming map, even when the
run starts on that map. The talent masters are the city officers, such as Chancellor Bren in Giant rock
City or Guard Captain Suke in Tulip City. There it chooses **Reset Talents**, switches only the talents
that differ, then **submit** and **Confirm**, and checks that the talents are on. It says what the reset cost.

The game charges 200 arnebia for every talent point the talents put on take, at every reset, even one
that changes nothing. A reset of 183 points costs 36,600 arnebia. So the bot never resets talents that are
already right. Before submitting, it also checks that the character has the talent points and the
arnebia for them, and changes nothing otherwise. A ticked talent the character hasn't learned is left
out. If no talent master can be reached, the run farms with the talents as they are.

When a farming run ends by itself in a town whose talent master is on that map, after the After farming
list, the bot puts the usual talents back. It never makes a trip just for that: a run that ends elsewhere
leaves them, and says so. The next run puts the farming talents on anyway.

### Medals for farming

The **Medals** page works the same way for medals, which cost nothing to change and need no NPC. Nothing
changes until you tick **Change the medals for farming**.

- **Medals to farm with:** every medal of the character, worn or in the bag, from the last scan. The ticked
  ones are worn while farming, and the others come off.
- **Put the usual medals back on when the run ends by itself, wherever it ends:** and tick them in **Usual medals**.
- **Tick the medals worn now, in both lists** fills both lists from the last scan.

Before a plan or a script that farms sets out (not a run started from Tools), the bot puts on each ticked medal that isn't worn. A medal of a kind already worn
takes that one's place, as the game does by hand: one Contribution Medal, one star medal, one medal of
each other kind. Then it takes off the worn medals that aren't ticked. Each medal waits about 10 seconds
after its own last change, so the bot changes the others meanwhile. Every change is checked. When a farming
run ends by itself, after the After farming list, the usual medals go back on, wherever the run ended; after you press **Stop** they stay as they are.

All Contribution Medals have the same name. Only their bonus tells them apart, so a run reads each one's
bonus once, with the details key, and the lists show it afterwards: "Contribution Medal (plus: When
attacked critical hit resistance increase 3)". This needs the agent that comes with this version: restart
the game once after updating.

## The bag

Open **Character → Bag and supplies (Ctrl+B)** to manage the items your character collects and the supplies it needs.

### Shards

For each shard, choose one of four actions:

- **Throw away**
- **Keep**
- **Store**
- **Sell**

If you have not assigned a shard to any of these lists, Uncle Farmer keeps it.

There are no buttons for moving a shard: select it in its list, then open the list's menu (the Applications key, Shift+F10 or a right-click) and choose **Move to throw away**, **Move to keep**, **Move to storehouse** or **Move to sell**. The selection moves on to the next shard, so you can sort a list from top to bottom without leaving it. The **Other items** page works the same way.

Shards marked **Throw away** are discarded right where your character is farming.

Shards marked **Store** or **Sell** are handled during a bag trip. If you want the bot to store or sell these shards, select **Sell and store by these lists** on the **Full bag** page.

To turn shards into gems, use **Tools, Gem Maker**.

### Other items

For items that are not shards, choose whether Uncle Farmer should:

- Keep them.
- Store them.
- Sell them.
- Throw them away.

### Supplies

Choose which potions and food Uncle Farmer should refill, and where it should get them.

The list offers one row for each thing your character uses, chosen as a dungeon run chooses them:
the potion named in the character's settings, else the one on a hotkey, else the strongest in the
bag. That is your red potions, your blue ones (only when the character uses MP), the pet's red and
blue potions and its food (only with a pet ticked), and a toolbox; then any other supply sitting on
a hotkey, such as pliers. Offered rows stay unticked until you tick them, and their amounts suit
what they cost (refilled at / filled up to):

- your potions: 30 / 200
- the pet's potions: 20 / 100
- the pet's food: 3 / 30
- toolboxes: 1 / 5 (one mends everything you wear)
- pliers: 10 / 50 (one mends a single piece)
- anything else: 5 / 20

An item no shop sells (the Super potions, which are crafted or come in gifts, or a dish from the
Chef) is offered from the storehouse only: when the storehouse has none left, the bot tells you
instead of buying something else. An item you add yourself gets the same amounts (one the bot doesn't know, a mistyped name maybe, starts as "Don't refill, just tell me").

A supply is one line for one item: adding a name that is already in the list selects that line and ticks it instead of making a second one. Saving keeps every line you made or changed, ticked or not (an unticked line does nothing, and keeps its numbers for later); only an offered row you neither ticked nor changed is not saved, because it is only a suggestion. If a profile still has two lines for one item, the bot fills the item up to the larger "fill up to" and buys it once.

Every town's pharmacist sells the Small, Medium and Large potions, yours and the pet's, except
Sunset City's: it has no Large potions, and the bot doesn't go there for them.

**Arnebia reserve** (the box *Never spend arnebia below*, at the bottom of this page): potions are bought, and gear is repaired at the blacksmith, only with the arnebia above this amount.

- It is the same number the tools use (the Gem Maker, the Potion Maker, Gathering, the daily chores and the others), so changing it here changes it there, and the other way round. Each character has its own. It is 20,000 unless you changed it, and **0 buys as before**.
- When the arnebia above the reserve cannot pay for even one potion, the bot makes no trip for it and says why, for example "not restocking Large Red Potion: the arnebia reserve would be used (20200 arnebia in the bag, 20000 kept, 450 each)". It says it aloud once for each potion in a run (every time for **Restock now**), writes it in the log each time, and tells you once where the reserve is set. Several potions held back for the same reason are one spoken line.
- When the arnebia above the reserve pays for only some of what is missing, the bot buys that many, never all or nothing, and the log says so. If the potion is still short afterwards, the "still short after restocking" line says that the reserve limited the purchase.
- A character that holds its arnebia at the reserve goes to the shop whenever it has earned the price of one potion above it, and buys what that pays for. There is no smallest purchase, so for a shop that is far away this can be a trip for a single potion. The fare of the trip is not held back by the reserve: if it takes the little that was above it, nothing is bought and the bot says so.
- When several supplies are short at once and the reserve applies to one of them, the ones already at or under their "refill when fewer than" amount are served first: they share what the reserve leaves. With the reserve at 0 the order of your list is kept.
- When the game sends no bag, the bot cannot tell how much arnebia is above the reserve. It makes no trip for the shop, says once "not restocking ...: your arnebia couldn't be read, so the reserve can't be kept", and looks again at its next check; the storehouse is still tried. That does not make the potions count as out of reach, so it does not stop the run.
- The storehouse costs no arnebia and is not held back. Neither is anything that is not a potion (food, toolboxes, pliers, the Hearthstone), nor a script's `buy` command, which is an order.
- Whether the run stops for lack of potions is still decided by **Stop when the potions run out**. A change to the reserve made in the window counts from the next run.
- The arnebia transfer has its own reserve, set in its window; it is not this one.

### Full bag

Choose what Uncle Farmer should do when the bag becomes full. The option to stop when the day's drop time runs out is under **Character → Settings → Fighting**, with the other reasons to stop (see "Drop time and the next level").

### Copying from another character

**Copy from another character** (at the bottom of the window) takes a part of another character's bag settings: its throw-away list, its sell list, its storehouse list, its keep list (each with what it leaves in the bag), its supplies, or its Full bag page. Choose the character, tick what to copy, and how:

- **Add to this character's lists:** the other character's items go into the same lists here; the ones only here stay.
- **Replace this character's lists with theirs:** the lists you ticked become the other character's; an item only here goes back to the bot's own default for it. A **Keep** choice made here is never taken away by a copy, so what you protected stays protected.

The window then says what changed, for example "Throw-away list: 23 put in, 4 already there". For the supplies, an offered row you have not ticked or changed is not counted as "already there": the other character's line comes in. The arnebia reserve is not copied: each character keeps its own. Nothing is kept until you choose **Save**.

A full bag means the bag has reached its carrying limit. By default, the bot keeps farming until the load reaches that limit. It can also treat the bag as full if the load stops increasing just below the limit while monsters continue to die.

You can set a lower limit if you want the bot to stop or handle the bag before it reaches full capacity. That is **The bag is full at (% of its load; crafting and gathering outside use it too)**: farming, the crafting tools (Gem Maker, Potion Maker, Craft equipment, the Enhancer) and gathering outside a gang's area all go by it (in a gang's area, only a bag at its whole load counts as full). In the secret room it goes by it too, but sells nothing there: see **Practising in the secret room**, under Daily chores.

**Equipment picked up while farming** has one box per rarity, as the game names them: Crude, Common, Sophisticated, Perfect, Rare and Legendary. None is ticked. The pieces of the ticked rarities are thrown away where the character stands, every so many minutes (30 by default, counted on the clock, so a trip to town counts too) and whenever the bag is full. Only pieces picked up during the run are thrown: a piece that was already in the bag when the run began is never thrown, whatever its rarity. Each piece thrown is written in the log with its rarity. With **Keep pieces with a bonus** ticked (the default), the bot first asks for each piece's details, as the G key does, and keeps one that has a "plus:" bonus. However many pieces with a bonus are kept, the pieces behind them are still looked at: a pass asks about at most 30 pieces it has not asked about yet (kept ones are remembered and cost no question) and throws at most 30 pieces without a bonus, and what is left waits for the next pass. This needs the agent that comes with this version: restart the game once after updating.

### Storing items now

Use **Store items now** in the game's menu in the Games list to move items to the storehouse according to your storage list.

The bot follows the **Store** list of **Character → Bag and supplies** (what you move there with **Move to storehouse**). It stores only the items on that list and keeps the required number of each item in your bag.

Items that are not on the list, or that belong to a different list, are left alone.

The bot walks to the nearest storehouse, using the same travel rules as a regular bag trip.

The log reports:

- Which items were stored.
- Which items were kept in the bag.
- Which listed items were not found in the bag.
- Which items the storehouse could not accept.

If the storehouse is full, anything that does not fit stays in your bag. A full storehouse still takes
more of an item it already holds; an item it holds none of is turned away (the game says "item
storage is full"). The bot says which items stay in the bag, and doesn't take them back to the
storehouse for the rest of the run, unless something is taken out of it, which can make room.

The storage list is read when the job starts. This means changes you make to the list before starting the job are applied.

### Triggers: jobs before and after farming

Open **Character, Settings, Triggers** to configure jobs that run before or after farming.

There are independent **Before farming** and **After farming** lists. Enabled actions run from
top to bottom, one at a time. Use **Move up** and **Move down** to change that order. To change
an action, select it and press **Enter**; **Delete** takes it out (the menu on the
**Applications** key has the same choices, and **Enable/disable**, which Ctrl+Space does too; Alt+Up and Alt+Down move it, Ctrl+N adds one). Existing profiles keep their enabled jobs
and original order until you edit them.

A step of an action this version doesn't have (a tool that a newer version added, say) stays in the list
and in the file when you save: it reads "Enabled, but this version doesn't have this action". Any key of a
step, or of a list, that this version doesn't know stays too. When a run reaches it, the log and the speech say that this
version doesn't have the action, and the list goes on; a step set to **Must succeed** stops the list, as
any failed step does. Turn it off, or remove it, to be rid of the message. The Autopilot's script of the
day leaves it out, with a comment saying so.

Above the Before farming list, **Skip this list when the run starts on its first farming map, or
next to it** (on by default) is for a Stop and a start again where the character was farming: when
the run starts on the map its plan farms first (the first spot of the plan, or the first `farm`
line of a script), or on a farming map one door away from it, the Before farming list is left out
and the run goes straight to farming, instead of a trip to town and back. The log says "already on
Margit Rainforest (5281), where this run farms first - the Before farming list is skipped", or
"right next to" that map. A run that starts in a town, even beside the farm or on its map, or anywhere else, or one
that first goes into a dungeon, runs the list as usual. If your plan always starts from a place beside its farm, untick
the box, or the list never runs: put what it does, such as restocking, in the After farming list instead. The After farming list isn't affected. Supplies and the bag
are still looked after: while farming, the bot goes to town by itself when a supply is down to
its minimum or the bag is full. Untick it if you want the list to run on every start.

Add or edit an action to choose an executable tool or one of your saved `.mwf` scripts, enable
or disable it, set its **Delay after success (seconds)**, and tick **Must succeed**. The
delay begins only after that action completes successfully and applies before the next enabled
action. Zero means no wait; the final action has no trailing delay. Stop cancels the wait.

**Must succeed** is set **separately on each action** (the profile file still keeps it under the old name `deterministic`). If that action fails, the remaining sequence
is skipped. A checked Before action that fails also prevents farming from starting. An unchecked
action's ordinary failure is logged and execution continues without its delay. A lost/frozen
game or pressing Stop ends the sequence regardless of this setting. Actions use the existing
tools' completion/error contracts: zero items processed or no refill trip needed is not an error.
A **Daily chores** action set to **Must succeed** fails only when something went wrong with a chore
(a menu that didn't come, a refusal, something that couldn't be confirmed), after the other chores
are done; a chore with nothing to do doesn't fail it, and neither does a bank that gives no money
and says nothing (the bank stays due).
Scripts run synchronously in the existing script interpreter; a missing or broken script is a
failed action, and its stop conditions do not leak into the surrounding workflow. Nor do the sounds it
mutes (`sound_mute`): the Sound Silencer's saved list is put back when the step ends, so the next step and
the farming that follows hear it, not the step's mute (see "Sound Silencer" for muting a whole run).

For example, put Clean the bag before Daily chores and set Clean the bag's delay to `600`.
If cleaning completes at 04:50, chores can start at 05:00. This is ten minutes after completion,
not a promise of a fixed reset time if the preceding work takes longer. Farming's daily-stop
deadline does not cut short an After sequence; normal Stop, pause and connection checks remain.

The familiar default jobs include:

- **Sell shards:** Runs **Sell shards now** from the game's menu in the Games list. It sells the shards on your Sell list at the nearest Shard Market.
- **Clean the bag:** Runs **Clean the bag now** from the game's menu in the Games list. It throws away only the items on your throw-away list, right where your character is standing.
- **Update shard prices:** Runs **Update shard prices** from the game's menu in the Games list.
  In these lists it is skipped while the prices were read less than 8 hours ago (on this PC, by
  any character): the log says how long ago, and the list goes on without a walk to the Shard
  Broker.
- **Gathering:** Runs the gathering task configured under **Tools, Gathering**.
- **Store items:** Runs **Store items now** from the game's menu in the Games list, following the storage list described above.
- **Restock supplies:** Runs **Restock now** from the game's menu in the Games list. It fills every supply that is switched on in **Character, Bag and supplies** up to its "fill up to" amount, from the storehouse first and then a shop, even when it is not yet down to its refill point.


## Fighting and staying alive

Uncle Farmer stands its ground and fights, even when several monsters attack at once. It does not turn its back on a group of monsters because they can keep following and attacking while it walks.

When several monsters are attacking and your HP is dropping, the bot uses your class's shields and powerful healing skills, as well as potions.

Damage-absorbing shields, such as Formless, can also be used while approaching or leaving a fight. They are not limited to the time spent attacking.

For melee characters, the bot prefers attacking a monster with fewer other monsters around it instead of jumping into the middle of a pack.

On a busy map, a monster another player stands nearer to than you do is often gone before you get there: measured over an hour on Underwater World, about one in four of those went to someone else, against one in ten of the others. So when two monsters are about as far, the bot takes the one nobody else is closer to; one that another player is nearer to counts as 15 steps further away. It never leaves such a monster out, since most of them still end up as your kills, and a monster that attacks you is fought first, whoever stands near it. Pets and summons don't count as players.

If no monsters are attacking but your HP is low, the bot rests before starting another fight. It rests up to **Rest until HP**, or up to **Rest before the next fight below HP** if that one is higher.

When an attack is pressed at a monster the game finds too far away, the game answers with a short sound
at each refused press (the "beep, beep, beep" you may hear). The bot listens for it while farming: at the
first one, it stops pressing at that monster, leaves it alone for 3 seconds and goes to the nearest one.
The log says so once for each monster.

While travelling, the bot only fights monsters that attack it.

### Attacking while moving

Tick **Attack while moving** under **Character → Settings → Fighting** (off by default). Your character then keeps walking while it attacks, when the bot farms or runs a tool. A character that fights from afar finishes a monster while walking to the next one; one that fights from close by still stops at each monster. A boss is finished standing: nobody else is walked to during its fight, not even from a monster beside it once the boss strikes you or your pet, or you have hit it.

If the server or the game won't have it, the bot says once that **Attack while moving** is off until the next login (or until the game is started again).

Your character may take more hits this way. To have it stop sooner, raise **Rest before the next fight below HP** and **Shields and big heals below HP**, or untick the box.

After an update, restart the game once.

### What counts as a monster?

Uncle Farmer follows the game's own target selection rules, the same rules used by the target key, **V**.

For example:

- Townsfolk, shopkeepers, and ducks or hens in towns are NPCs.
- Guards and summons belonging to other players are not treated as enemies.
- These characters and creatures are never attacked by the bot.

Before every fight, Uncle Farmer checks that the target key is set to enemies. If it is not, the bot switches it back.

When talking to an NPC, it switches the target setting to NPCs instead.

### Rage, marks, and combos

Warriors, Orcs, Hunters, Assassins, and Mages use the accumulation-points key, **T**, during fights. The bot presses it every one and a half seconds. While the game may speak, which reads every answer out, every six seconds. For a Mage, only once enough Ice Arrows have hit to have built five Ice Spikes.

The game uses these accumulated points for abilities such as rage, marked targets, and combos. They can also affect fusion power and your pet's amiability.

The bot checks the available points before using skills that require them. For example:

- **Execute**, **Whirlwind Slash**, and **Battle Cry** are used only when enough rage is available.
- A Warrior's **Whirlwind Slash**, left on Auto, is used only on two monsters or more, or in a long fight.
- **Marked Shot** is used when at least two targets have marks. It requires at least three marks when there is only one target.
- A Mage's **Ice Arrow** is not used at five Ice Spikes, unless Ice Finger is activated.

### Potions and deaths

When you use your last red or blue potion, Uncle Farmer stops the run and takes your character to the plan's ending destination. With **Before stopping, practise in the secret room** ticked, a farm goes to practise there first, where no potions are needed: see **Practising in the secret room**, under Daily chores.

There is one exception: if a restock rule can refill the potion, the bot can restock instead of stopping. A rule that your arnebia reserve keeps from buying (the arnebia above the reserve does not pay for one potion) cannot refill it: the bot says "red potions can't be refilled: the arnebia reserve would be used" and then stops as usual. With **Stop when the potions run out** switched off it does not stop, and only the restock's "not restocking ..." line tells you.

The bot also warns you when only 20 potions remain.

You can configure this behavior under **Character → Settings → Potions**.

A time between potions you set there (**Set the time between potions myself**) is never shorter than the potion's own cooldown plus 0.3 seconds, for your potions and the pet's: with a shorter one, the bot waits the potion's own. A potion whose cooldown the game hasn't shown yet is drunk at the time you typed.

While a speed fusion is on, the bot goes by your character's own maximum HP and MP: what the beast adds starts empty and goes when you get off, so no potion is drunk to fill it, and it neither rests nor counts as low HP. A script's `hp_pct` and the **status** reply go by it too. No heal or support skill is pressed meanwhile, as the game takes none. In a danger zone or on a poisoned map, where the beast stays on, its HP is filled as before.

**Stopping after deaths**

Under **Character → Settings → Fighting**, tick **Stop at a death number I choose** and set **Stop at death number** to the death that ends the run. With 3, the character may die twice and the run goes on each time; the 3rd death is the one that ends it. (The XP loser window counts the same way: **Stop after at most this many deaths** stops the run at that death itself.)

After that last death, the character first respawns in the city. Only after respawning does the bot stop the run, so your character is not left lying dead.

If you untick **Stop at a death number I choose**, the bot never stops because of deaths. It respawns and returns to farming each time. It does the same while it follows a player (the `follow` command): the death number isn't applied there. (A character called with `come` is not following: the death number still applies.)

### Your own skills

Uncle Farmer reads the skills assigned to your character's keys. It checks both skill-key pages, including whichever keys you have chosen.

It also reads the game's skill descriptions to understand what each skill does.

The bot uses this information to help your character in several ways.

**Healing**

Sorceresses and Priests use their quick healing skills, such as Healing Wave or Heal, when their HP falls below 85%.

They can use these skills both during fights and between fights.

Red potions then act as a backup and are used only when HP falls below half. While there isn't enough MP left for the heal skill, the bot doesn't press it, on your character, the pet or a teammate, and red potions are used at their usual mark again. It heals with the skill again as soon as the magic is back.

The bigger healing skills, such as Sorceress totems or a Priest's Light of Miracles, wait in the same way, each for its own MP cost, and are used again as soon as the magic can pay for them. While Soul of Redemption runs, healing skills cost no MP, so they are not held back.

The skill keys and talents are read at the first fight, and again after a pause: you can move a skill or change a talent while the bot is paused.

**Buffs**

Long-lasting buffs, such as Strong-Arm Aura, Battle Cry, and Requiem, are kept active. The bot casts them again when they expire or when the game reports that they have been removed.

Shorter buffs, such as Bull's Eye, are used to prepare for difficult fights and fights against groups of monsters. Some classes keep theirs up in every fight, such as an Elf's Scorch or a Mage's Winter Horn.

**Removing debuffs**

The bot checks how many debuffs affect your character using the response to the **R** key.

If your class has a skill that can remove debuffs, such as Soul Purify, Holy Light, Purification, or Dispel Magic, the bot uses it. A Priest also uses Group Dispel, when Holy Light is cooling down or on no key.

Some debuffs cannot be removed by these skills. Poison is one example. The bot leaves those effects alone until something changes.

The bot presses no dispel while your MP can't pay for it. If the game shows that the dispel never went out three times in a row (a wrong key, say), the bot says once that it doesn't go out, and leaves those debuffs alone until their number changes. It can tell only for a dispel the game reports: a Priest's, a Sorceress's, an Elf's, and any other once it has been seen cast.

**A hit while a skill is being cast**

A hit breaks a skill that takes time to cast, such as Divine Fire, Sear or Ice Arrow, unless a shield holds: Ice Shield for a Mage, Magic Shield for an Elf (once the bot has heard it go up). The bot stops pressing a skill a hit has broken, rather than starting it again under the blows. A heal cut short is pressed again.

While a skill is being cast, the bot presses nothing else. With **Press a skill again and again until the game casts it** unticked, it does so only for Ice Arrow and for the Elf's channels cast without Blazing Combo, so a skill the game refused doesn't hold the others back for its casting time.

**Dangerous situations**

The bot treats these situations as dangerous:

- Your HP falls below half.
- Three or more monsters are attacking you while your HP is below 75%.

It responds in stages:

1. It first uses a shield that allows you to keep fighting, such as Formless, Ignore the Pain, Summon Spirit, or Ice Shield.
2. It then uses a powerful healing skill that can be cast immediately, such as Sorceress totems or a Priest's Light of Miracles.
3. When HP falls below 30%, a shield that prevents attacks is also acceptable, such as Turtle Guardian.
4. A shield that prevents movement, such as Ice Barrier or Soul of Redemption, is saved for the most dangerous situation: HP below 25%.

These skills are cast while standing still. The bot does not walk toward a monster just to use one of them.

### Combos

Some talents make one skill prepare the target for another skill. These combinations are called combos.

Uncle Farmer reads which talents you have activated. Each class has two talent paths that exclude each other, so a talent from the other path has no effect.

The bot uses the available combos when the skills involved are assigned to your keys.

You can see the detected combos in two places:

- At the beginning of a run, in the Log tab.
- In **Character → Overview**, after the character scan.

Here are some examples:

- **Cleave Combo:** Uses Sweep Attack immediately after Cleave, and keeps it for that (unless Sweep Attack is set to **Whenever it's ready**, or the bot can't press Cleave).
- **Severe Wound:** Uses Rupture after a critical Cleave, if the monster still has at least three times as much HP as that Cleave took from it, so that the bleed isn't wasted on a monster about to die. Long fights, against a boss or a monster with at least three times your maximum HP, still get Rupture as a normal bleed.
- **Spiritual Concentration:** After a critical hit, uses the Sorceress's biggest attack for a few seconds (not a damage over time, which lasts far longer than those seconds).
- **Powerful Leap Attack:** Starts with Leap Slash, then immediately uses the next skill. The global cooldown is halved.
- **Ice Finger:** Uses Aqua Jet, then Ice Arrow to condense the target, followed by Ice Lance for three times its normal damage.
- **Ice combos without a talent:** Uses Ice Lance immediately after Frost Nova freezes the target. It also uses Ice Arrow instead of Magic Sphere to open on an untouched monster far off, and just before Ice Lance is ready, because Ice Spikes increase Ice Lance's damage (see **The Mage**).
- **Freezing Cold:** Uses Ice Storm with its shorter cooldown.
- **Enhanced Explosion:** Applies Corrosion Spell to the target, then uses Skeleton Explosion, which always critically hits that target.
- **Divine Whip:** Keeps Mind Whip active on the target and uses Divine Nova while it is active.
- **Steady Hands:** Uses Aimed Shot just before Rapid Arrows or Marked Shot.
- **Ignition:** Uses Ignition once Pyroblast and Blazing Storm have built up all five fire elements.

Some combos also depend on critical hits. These include Severe Wound, Spiritual Concentration, Call of the Wilderness, Flame Combo, Crisp Wisdom, Wisdom, Dead Toxin Surge, Enrage, and Blazing Combo.

When a critical hit ends a skill's cooldown, the bot uses that skill next.

Critical-hit combos require **agent version 28 or newer**, which provides the bot with information about critical hits.

To disable these combinations, untick **Use the combos of the activated talents** under **Character → Settings → Fighting**. The Assassin's own order (below) does not depend on that box.

The Elf's Pyroblast and Blazing Storm are channelled skills that only the Blazing Combo frees. Without that talent, or with the box unticked, they are never cast, even when you set them to **Whenever it's ready**; the bot says so when it reads your skills.

If you don't have the Blazing Combo talent, you can tick **Channel Pyroblast and Blazing Storm without Blazing Combo (Elf)** on the **Fighting** page of Advanced settings (off by default). The bot then casts them through their casting time: Blazing Storm when it would hit two monsters or more, Pyroblast otherwise. As with any skill that takes time to cast, it does so only when no monster's next blow would break it (or under your Magic Shield), never while walking, and only when your MP can pay for it. With the talent, nothing changes.

**Suppress and Vengeance**

The game only takes a Warrior's Suppress after the monster dodged your last attack, and an Orc's Vengeance after you dodged an attack. Tick **Use Suppress and Vengeance right after a dodge** on the **Fighting** page of Advanced settings (off by default) and the bot uses them at that moment: Suppress on the monster that dodged, before your next attack, and Vengeance within 3 seconds of your dodge, once for each dodge. This needs **agent version 28 or newer**. A skill set to **Never** is left alone; one set to **Whenever it's ready** waits for the dodge too. With the box unticked, nothing changes.

### The Mage

Left on **Auto**, a Mage's skills go like this:

- **Ice Lance** whenever it is ready. It does three times its damage to a monster Frost Nova froze.
- **Ice Arrow** opens on a monster nothing has touched, at least 6 steps away, while nothing strikes you; Ice Lance follows. Otherwise it takes Magic Sphere's place only to build an Ice Spike just before Ice Lance is ready, since its 1.5-second channel comes before the global cooldown and an arrow takes twice a sphere's time. It is never used without Ice Lance on a skill key.
- Ice Spikes are yours, and stay until an Ice Lance uses them up. At five, Ice Lance goes first and no arrow is used, unless you have Ice Finger. Once enough arrows have hit, the bot reads them with the accumulation-points key, **T**.
- A hit breaks the arrow's channel, unless your **Ice Shield** holds. While a monster strikes you, the arrow is used only under the shield: one the bot saw you cast less than 30 seconds ago, with no HP lost since (the shield takes the damage until it is used up). If a blow lands while an arrow is being cast, the bot stops pressing it, and once your HP has gone down it goes on to the next skill at once. Otherwise no other skill is pressed while the arrow is being cast.
- **Frost Nova** also freezes two or more monsters striking you without a shield when an Ice Arrow would come right after it, however far your target stands, except when a boss is among them, or while your Blizzard or Aqua Jet would break the freeze.
- **Ice Shield** goes up at the first strike, once a monster is striking at you, and again whenever it is ready while you are struck. A fight starting is not enough. It also goes up at once when walking off from a boss.
- **Winter Horn** and **Cold Winter** go in every fight. In a dungeon, Winter Horn waits for a strong monster, a boss or a group of three.
- **Ice Barrier**, which lets you neither attack, move nor cast, is only the very last thing, under 25% HP (see the shields above), and then not for another 30 seconds, as its text allows. The bot never takes it off. Set it to **never** if you don't want it.
- **Blizzard** is cast on a target up to 16 steps away; its ice falls 10 yards round it. It is not a channel, nor is Aqua Jet: you can walk while they go on.
- The game sends no report of Cold Winter, Ice Barrier, Ice Shield, Retract the Barrier or Blizzard: the bot knows them by the sound the game plays. With an older agent, which can't hear sounds, Ice Shield, Ice Barrier, Cold Winter and Blizzard are pressed once and left to their cooldown (Ice Shield or Ice Barrier again a few seconds later when your HP keeps falling), and the arrow is never used while you are struck.

### The Assassin

The Assassin has an order of its own, worked out from its skill and talent texts:

- **Getting there:** the Assassin walks up to the monster itself (with **Attack style** on Automatic): its first hit is then Kidney Strike, not the base attack pressed all the way in. A walk to a monster more than 12 yards off starts with **Shadow Steps** when it is ready. From 8 to 20 yards, **Leap Gouge** teleports it beside the monster - only when nothing is hitting it, since a hit breaks the 2.5-second channel, and only with combos to spend in the window it opens.
- **The critical window:** Kidney Strike and Leap Gouge give 100% critical hit for 10 seconds (they share their cooldown). Relentless Slash gives its 8 combos back on a critical hit and hits 30% harder each time, so the bot presses it again and again through the window. Kidney Strike is used only with at least 8 combos to spend in it, and not on a lone monster about to die (the window is on you, so another monster nearby takes the rest of it).
- **Piercing Shriek** (+50% critical hit for 2 minutes) is kept up: while it is down, the combos are saved for it instead of being spent at 8. A full bar is always spent, and if the bar doesn't reach 20 within 20 seconds the bot spends for 20 seconds before saving again.
- **Then:** Fan of Knives (no combos) on two monsters or more; Relentless Slash while Piercing Shriek is up or its bonus is building, else Rapid Sting; Puncture and Slit Throat on a long fight; Blade Fury Dance (20 combos for one sweep) only on four monsters or more.

Skills set to **whenever ready** still go first, and skills set to **never** are left out. Without the accumulation-points key (T), nothing is saved for Piercing Shriek.

### Empty keys

When a run starts, Uncle Farmer checks whether the skills and items it needs are assigned to keys.

This includes:

- The skills it uses.
- Your selected potions.
- The toolbox.
- The hearthstone.

If one of these is not assigned to a key, the bot can place it on an empty key.

An empty key is a key that has nothing assigned to it. This can be either:

- An empty skill key.
- An empty hotkey from **1** to **=**.

The game assigns skills through the skill panel using **Ctrl+Alt+key**. Items are assigned through the backpack using **Ctrl+number**.

The bot never overwrites a key that already has something assigned to it. This includes a hotkey that previously held a potion but is now empty because you ran out.

**Replacing used-up potions**

The bot also checks your keys while a run is in progress.

If the red or blue potion assigned to a hotkey runs out, or the game replaces it with something else, the bot checks whether your backpack still contains potions of that type.

If it finds more, it announces the change and assigns them to an empty hotkey between fights.

A potion you chose by name that has run out is not replaced by another one: the bot says so once, and with none of that potion left the run stops, or a restock trip brings it. A key typed in an old profile that has nothing left on it is different: with the potion left on automatic, the best other potion of its kind is drunk instead, and the bot says so once. While one of your red or blue potion stacks is down to 20 or fewer, the bot reads the hotkeys and the backpack every few seconds instead of once a minute, so it notices the last one being used. **Stop when the potions run out** stops the run only when no potion of that colour is left (with a potion chosen by name: none of that potion), and not when a supply row can still bring some on this run (never inside a dungeon, and never when following a player). A class that heals with its own skill (Sorceress, Priest) with **Heal with the class's own heal skill** ticked goes on without red potions only while it drinks blue ones: it says "no red potions left - healing with skills only"; blue potions still stop it. With **Use MP potions** unticked, or with no blue potion to drink and no supply row that can bring some, it stops when the red potions run out and says why: the heal skill alone would run out of magic. A potion that is only in the bag, on no hotkey, is listed as "in the bag, not on a hotkey": with agent 40 or later the bot drinks it in a fight too, and with an older one between fights.

If no empty hotkey is available, the bot uses items directly from the backpack between fights.

**Missing skill keys**

The game can only cast skills assigned to skill keys.

If there is no empty skill key for a skill the bot needs, it cannot cast that skill. It tells you which skills are missing and identifies keys that repeat skills already assigned elsewhere, so you can decide what to change.

**Skill page 2**

The game has two pages of skill keys, and the bot uses both. It presses a skill of page 2 without turning the page, through the game's own key method (with **Press skills through the game, not the keyboard** ticked, as it is by default, and a game restarted since this version). The page is still turned for a cast on yourself with Shift (a dispel), to put a skill on a key, and back to page 1 for a skill of page 1 when page 2 is up. If you don't want page 2 used at all, tick **Use only the skills of page 1 (never turn to skill page 2)** under **Character → Settings → Fighting** (unticked by default). Then:

- the skills on page 2 are left alone: no fight, trip or guard uses them, so the bot never turns the page there. The log names them once: "skill page 2 left alone (only the skills of page 1 are used): ...";
- the empty keys the bot fills are those of page 1 only. A heal, shield, dispel or buff it needs that is only on page 2 is put on an empty key of page 1 if one is free (a teleport skill for a trip is never put on a key: it is opened from the skills panel when it is on none); else it says what is missing, as above. Attack skills are never moved: put the ones you want on page 1;
- the Keyboard Manager still applies a keyboard profile to both pages, as you asked it to, and leaves page 1 shown.

You can turn off this automatic key assignment behavior on the **Fighting** page.

### Repairs

**Repair gear** (**Character → Settings → Fighting**) says how your equipment is repaired:

- **Toolboxes from the bag, else the blacksmith** (the default): a toolbox, and when no toolbox can do it, a city blacksmith.
- **Toolboxes from the bag only**: the bot never goes to a blacksmith.
- **No repair**: nothing is repaired, and **Stop if broken gear can't be repaired** has no effect (it is greyed, and keeps what you had set).

When the game first warns that your equipment is about to break, Uncle Farmer repairs everything your character is wearing.

A toolbox's level limit is the level of the equipment it repairs, not your character's:

- **Small Toolbox:** equipment up to level 60.
- **Large Toolbox:** equipment up to level 80.
- **Alloy Toolbox:** equipment of any level.

The bot asks the game for the details of each damaged piece, once per piece and run, to know its level (your screen reader may read those details). It uses one toolbox, the cheapest one that covers the damaged pieces, whether it is on a hotkey or only in your backpack: a dearer one on a hotkey is not used instead. A toolbox that reaches none of them is not used, so a Small Toolbox is never spent on a level 70 sword.

The bot does not use pliers.

If a piece's level can't be read, your character's level is used instead. If that is unknown too, the bot first reads the character sheet, and if it still doesn't know, it uses an Alloy Toolbox.

**When a toolbox cannot repair everything**

Sometimes a toolbox cannot do the job. For example:

- The game refuses to use it.
- Its level limit is too low for a damaged piece.
- Some equipment remains broken after using it.

In these cases, the bot immediately tries the next stronger toolbox you carry.

If a toolbox is assigned to a hotkey from **1** to **=** and a piece is already broken, the bot uses it immediately, even during a fight. While the gear is only about to break, it waits for the end of the fight, 30 seconds at most, and then uses it in the fight.

If the toolbox is only in your backpack, the bot waits until the fight is over before using it.

**A piece a toolbox doesn't keep repaired**

When the game says a piece is about to break again within ten minutes of its repair, three repairs in a row, the bot stops spending toolboxes on it and says so, with its name. With **Toolboxes from the bag, else the blacksmith** it takes the piece to the blacksmith; else it leaves it as it is until it breaks, and then repairs it like any broken piece. Your other pieces still get their toolbox. The piece counts as any other again once the blacksmith has repaired it, once it breaks, when you take it off, or when it has stayed quiet through ten minutes of fighting. Each run counts afresh.

**The blacksmith**

With **Toolboxes from the bag, else the blacksmith**, the bot goes to a blacksmith when no toolbox can do it: you carry none, the game turns them down, or a piece is still broken after the last one. It finishes its fight, goes to the nearest city blacksmith, chooses **Repair equipment**, and repairs only the pieces the game warned about and the broken ones, at 1,000 Arnebia each. It never goes below your arnebia reserve (*Never spend arnebia below*, 20,000 unless you changed it): with less than the reserve and one piece's fee it doesn't go at all, and there it repairs only what fits above the reserve, broken pieces first. A broken piece the reserve keeps it from repairing stops the run, when **Stop if broken gear can't be repaired** is ticked. Then it goes back to what it was doing. It confirms a piece only when his list asks 1,000 Arnebia or less for it, and no diamonds are ever spent. It goes at the warning already, so that the piece doesn't have to break first.

When a toolbox covers only some of the damaged pieces, it is used for those, and the pieces above its limit go to the blacksmith. Where a piece's level can't be read, a toolbox whose limit is under your character's level is used once: if the same piece warns again within ten minutes (it wasn't mended) and no toolbox you carry covers your level, the bot goes to the blacksmith instead of spending another one. If a piece breaks that no toolbox has been used on yet, and the blacksmith can't mend it or can't be reached from where you are, a toolbox is used after all. A toolbox that left a piece broken is not spent again while the bot waits to get to the blacksmith, in a dungeon for instance.

When it goes:

- between fights while farming, on the way of a trip, between two gathering spots, or before entering a dungeon;
- at the end of a run, for what is still warned about or broken, before it goes to the end place (with **Stay where you are** it comes back afterwards). Not after you press Stop, after a stop for the gear, when a player called your character, or after dying on the way to him at the end or with the death that ends the run;
- never from a dungeon, a wedding hall, a secret room or a gang's area: it waits until you are out;
- not while a server restart is close;
- once the run is on its way to the end place, it neither goes nor stops for the gear: the next run repairs a broken piece, and a piece that was only warned about is repaired when the game warns again or it breaks.

The walking assistant, keyboard tools, **Check only** and losing experience on purpose never go to the blacksmith: they behave as with **Toolboxes from the bag only**. So does a map you can't walk back to, such as a gang base.

While following a player, the bot leaves them for the blacksmith only where it would otherwise stop: a piece is broken, no toolbox can repair it, and **Stop if broken gear can't be repaired** is ticked. It repairs, goes back to where it left, and looks for the player again, teleporting to the team leader if it can't find them. For a piece that is only warned about, or with that box unticked, it keeps following.

If the blacksmith can't do it (not enough Arnebia above your reserve, his menu doesn't come, the piece isn't on his list, his list asks more than 1,000 Arnebia, or your character dies on the way), the bot says why. A passing problem, a death included, is tried again after ten minutes, three times in all. A piece that is already broken stops the run at the first failure (a bag the game didn't send, so that the reserve can't be checked, only at the third), when **Stop if broken gear can't be repaired** is ticked, unless you carry a toolbox that hasn't been used on it yet: that one is used first.

**When the gear can't be repaired**

If equipment is already broken and nothing can repair it (no toolbox, and with the blacksmith choice, not the blacksmith either), the bot moves to a safe location and stops. It ends the run, also from a trip to sell or restock, a daily chore or a tool: a **Before farming** list and the chores still to do are left. When it comes while farming, the **After farming** list still runs and your **After farming** choice (close the game, shut down the computer) still applies, as after any farming that ends by itself; a step of that list that runs into the same stop ends the list there. If that comes up during a fight, the stop follows as soon as the fight is over. The stop only happens with **Stop if broken gear can't be repaired** ticked. With it unticked, the bot goes on.

**About old equipment warnings**

Only warnings that appear while Uncle Farmer is running count as new repair warnings.

Mist World keeps the last warning for an item while the game remains open. This means a warning from an earlier run, when the equipment was already repaired, is ignored.

For example, running **Sell shards**, **Update shard prices**, or **Clean the bag now** will not waste a toolbox repairing equipment that is already fine.

However, if the game actually shows equipment as broken, Uncle Farmer repairs it immediately, regardless of when it broke.

### Fusion beasts and your pet in fights

**Fusion beasts**

Uncle Farmer waits until there has been no attack on your character or pet for six seconds before transforming into a fusion beast.

Every hit, or any decrease in your HP, restarts this six-second wait.

There is one exception: the bot does not delay getting off a Swift beast before fighting. Swift beasts prevent the use of skills, so the bot must leave that form when combat begins.

Sometimes the game refuses a transformation. When that happens, the bot continues without the beast and tries again later.

The retry intervals increase over time:

- After 10 seconds.
- Then after 20 seconds.
- Then 40 seconds.
- This continues to double, up to a maximum interval of ten minutes.

The walking assistant also starts at 10 seconds, but never waits more than one minute.

The same intervals apply when the game refuses the beast at the entrance of a danger zone or of Polson Wetland. When the bot gives up going in for low HP or fusion power, it waits one minute, then two, and so on, up to ten minutes.

The Log tab reports the failed attempt and reports again when the beast is finally activated.

**Which pet comes out**

The ticked pets come out, the first ready one first. With none ticked, no pet is taken out, unless you tick **With no pet ticked, take out my highest pet** (Character → Settings → Travel and pets; off by default). The game's pet list gives no level, so the bot then reads each pet's description once per run, between fights, and takes out the highest one that is ready. When a higher one is ready again, it takes the place of the one out. Two pets of the same level go by the order of the pet list. A pet whose description doesn't come is not taken until it does, and the bot says so. Your ticks are left as they are. A pet eats potions and Rice Rolls, which is why the box is off by default.

**Protecting your pet**

Uncle Farmer also monitors your pet's HP.

If the pet loses at least 2% of its HP within three seconds, the bot assumes that nearby monsters are attacking it. It prioritizes fighting those monsters, even if the game does not identify which monsters hit the pet.

There are two exceptions:

- A monster already attacking your character is finished first.
- A monster that is nearly dead is also finished first.

The bot stops treating nearby monsters as the pet's attackers once the pet's HP has remained unchanged for six seconds.

If the pet is out of sight or its HP cannot be read, the bot does not make assumptions about attacks on it.


## Tools

### Keyboard Manager

Right-click a logged-in character and choose **Tools → Keyboard Manager**. Select **Capture current keys** to load the game's two combat skill pages, profession skills, number-row item slots, and quick phrases. Enter a name and choose **Save profile**. Use **New profile** to start with an empty draft, or enter a different name to save a copy.

Use **Edit binding** on each tab to change a slot. **Toggle preparation** on a bound self-buff or shield to cast it on yourself when the profile is applied. A slot marked **Leave unchanged** keeps its current game binding. The **Number keys** tab holds items, fusion beasts and pets, as the game's number keys do.

**Shared with** decides who has the profile: **This character only**, **Every Elf character** (every character of its class; Elf here) or **Every character**. A shared profile shows in the Keyboard Manager of each of those characters, so a new character gets its keys back in one go. When two have the same name, the character's own comes first, then its class's, then everyone's.

Applying puts on what the character has and names the rest at the end: a skill it hasn't learned, an item missing from the bag, a fusion beast or pet it doesn't own, a key the game didn't take. Skills are found by the game's own number (the same for every character of a class, whatever the skill's level), else by name. Fusion beasts and pets are each character's own, so on another character they are found by name; a pet by its exact name, the name you gave it included.

**Delete profile** asks first, and when a Before farming or After farming list, or a saved script, names the profile (and the character wouldn't find another profile of that name), the question lists them and the answer is No unless you choose Yes. The steps of those lists are then **disabled, not deleted** (see **Run → Disabled items**), the box after the deletion says so, and a profile saved again under the same name enables them again; a step that was set to stop the run if it failed (its Must succeed box) stops doing so, and the question says it. A script is never changed: it still stops at its `keyboard_profile` line. Saving a profile to another **Shared with** scope does the same for the characters that no longer find it, and asks first, listing them; the box afterwards says "Moved keyboard profile ...".

Choose **Apply profile** while out of combat and with game menus closed. For automation, add **Apply keyboard profile** under **Character settings → Triggers → Before farming** or **After farming**. The Before farming list can be skipped if you start on the farming map. Use that tab's checkbox to control when it runs. Schedules can run either trigger sequence or a saved script with a `keyboard_profile` command. Place that command at the point where your script needs a different layout.

### Sound Silencer

Select a game and choose **Tools, Sound Silencer** from its context menu. The dialog directly shows
the numeric Sound ID input, Add button, Sounds and Muted Sounds lists, and Save button.
It uses the existing audio hook; no duplicate hook or live-listening subscription is installed.
The game can remain open while the dialog is open.

Add one available numeric ID at a time
(1–99999), then use right-click or Shift+F10 to **Move to Mute List**, **Move to Sounds List**,
**Rename**, or **Remove**. In either list, Enter (or Alt+Right from Sounds, Alt+Left from Muted Sounds)
moves the selected sound to the other list, F2 renames it, Delete removes it and Ctrl+N goes to the
Sound ID box. Each of them is said aloud. Named entries appear as `Background Music (1234)`; unnamed entries show
only their numeric ID. Optional names may be cleared; IDs and mute flags are preserved.
Duplicate IDs are rejected. All edits remain a draft until **Save**. Closing discards changes
since the last Save. Save stores both lists and names in settings.json and then applies the
saved mute rules, then closes after successful application, like the other tools, and the main
window says "Sound settings saved and mute rules applied." If the game's sound files cannot be read,
the sounds already in the lists can still be moved, renamed, removed and saved; only adding is
unavailable. If saving or
application fails, the dialog stays open with its error and editable draft. If the game disconnects,
the choices are still saved and the dialog clearly
reports that live muting could not be confirmed. Disk-save failure leaves live audio unchanged.

Saved rules are app-wide and restore automatically when the app starts or a new game connects.
A script may change live muting while it runs: a script's `sound_mute` replaces the game's whole
list, the saved rules included, for as long as that script runs. When it ends, however it ends
(finished, a stop rule, the Stop key, an error, a lost connection or Uncle Farmer closing), the saved
rules are put back on that game, and the log says so. Nothing saved, or nothing muted in it, means the
sounds the script muted play again. A script used as a step of the Before farming or After farming list
is a script like any other: the saved rules are put back when that step ends, so the next step and the
farm that follows hear them, not the step's mute. To mute a whole run, put `sound_mute` at the top of the
script that farms, before its `farm` line (below its `login` line if it has one, because `login` must stay
the first line; a plan can be saved as a script with **Save as script** in the plan editor, then
edited), choose Run, Autopilot's "One script of the day" (its steps are lines of that one script), or save
the sounds in the Sound Silencer. While a script is muting a game, a Save in the Sound Silencer
keeps your list but does not apply it to that game yet: the main window says "Sound settings saved. A
script is muting this game's sounds: the mute rules are applied when it ends." and the new list goes
in when that script ends. A game whose saved list could not be put back (its connection broke, or
settings.json could not be read or is not valid just then) is left as it is, tried again every few
seconds, and said aloud if it keeps failing; the saved list is never taken for an empty one. Choosing
Save in the Sound Silencer for that game puts it back at once. When no list is saved, a game that a
script muted before Uncle Farmer was closed in the middle of the run is told "no muted sounds" once
when Uncle Farmer sees it (asked again a few times if the game is slow to answer, and never reported
to you: it is only a look). A script that never uses `sound_mute` leaves the Sound Silencer alone. Corrupt configuration is logged and does not silently
clear live mute rules. If settings.json can't be read when the dialog opens (another program has it
open), or the saved list is not valid, the dialog opens with the reason, says it aloud, and keeps
Add and Save off: the saved list is never taken for an empty one and written over. When it is the
game's restore that can't read the file, nothing is changed and it tries again a few seconds later.
Existing audio lines use supported MUTE controls and subsequent signed-PCM
writes become silence; already-buffered audio without hardware MUTE may finish first.

Uncle Farmer includes several tools for tasks outside regular farming. You can run them manually from the **Tools** menu or use them in scripts.

Some tools can use craftsmen from your own gang, another gang, or the nearest city. Gang craftsmen are found in the **Outer Hall** of the gang's base. Each gang sets its prices as a share of a city's, one for its members, one for its allies and one for everyone else; the gang's manager in the outer hall shows them. Your own gang's are cheaper than a city's, an ally's nearly as cheap, but another gang's can cost more than a city (170% for gems in one gang).

When using another gang's craftsmen, enter that gang's name. The bot looks for it in the Gang Entrance's **Allied gangs** list first, then in **All gangs**. "My own gang's" always means your gang: started in an ally's base, the bot goes to your own gang's craftsmen. The bot knows whose base it stands in by the base's name ("Disorder Guild encampment").

A run started in an ally's or another gang's outer hall comes back to it at its end by that gang's name (the first time, before the bot knows your own gang, it may go into your gang's base first and on from there); one started in your own gang's base, either hall, comes back by your own way in (other gangs' inner halls are for their members only).

The tools, the potions of the supply restock and the blacksmith respect your arnebia reserve (the Arnebia transfer uses its own). With less than the reserve and the blacksmith's fee, he repairs nothing, and a broken piece then stops the run (with **Stop if broken gear can't be repaired** ticked). The reserve does not hold back talent changes, ride fares or the other supplies.

Most tools also have a **Check only** option. This sends your character to the relevant NPCs, reads the actual prices and chances, and tells you what the tool would do. It does not spend anything or perform the task. The character stays where the check ends (if the check walked it among monsters, it goes on to the nearest map without them), and a check made inside a dungeon neither farms it nor leaves it.

**Check only** saves nothing: what the window shows is used for that check alone, and the bot ends it with "Check only: nothing was saved or bought." The window shows the same again when you open it, until Uncle Farmer is closed or you press **Cancel**: **Save** or **Start** keeps it. Schedules, triggers and scripts go by what is saved.

### Gem Maker

Open **Tools, Gem Maker** or press **Ctrl+G**.

The Gem Maker has three jobs.

**Make a gem**

Choose the gem, the level you want, and the quantity: this many more, as many as possible, or until the bag holds this many (the gems you already have count, so starting again after an interruption doesn't make too many).

The tool uses the gems and shards already in your bag. If it needs more Level 1 shards, it fetches them from your storehouse or buys them from the Shard Broker.

It collects shards in batches based on how much room is available in your bag. It respects your **Bag full at** setting.

The Shard Broker can sell no more than 2,000 shards in one purchase. The Gem Maker works out each batch using the available bag space and your spare arnebia. When collecting from the storehouse, it takes a bagful at a time.

Tick **Put finished gems in the storehouse** to keep the bag from filling with finished gems. The Gem Maker takes the gems of the level you asked for to the storehouse at two moments: just before it gets more shards (so the bag has room for them), and when the job ends, however it ends. They still count toward your number, so the job ends when you have made enough, whether they are in the bag or the storehouse. Gems of that level that were already in your bag go too. It is off by default. If the storehouse is full, the gems stay in the bag, storing is switched off for the rest of that job, and the job goes on.

**Make the most of my bag**

This job uses every shard in your bag to make gems. It then upgrades each gem colour as far as possible.

**Stock shards**

This job buys Level 1 shards of the chosen gem from the Shard Broker and puts them in the storehouse, so a later Gem Maker run can take them out instead of shopping. Set **Number of shards to stock**. The price limit works as in **Make a gem**. It buys a bagful at a time, in batches of at most 2,000, stores it, and repeats. It does not hold back arnebia for the craftsman's fees, because nothing is made. It stops when it has the number, when your arnebia reserve would be reached, when the price is over your limit, when no more shards are sold, or when the storehouse is full. Level 1 shards of that gem that are already in your bag go to the storehouse first and count toward the number, so only the rest is bought. **Check only** reads the price and buys nothing.

**When the job stops**

The Gem Maker continues until the job is complete or it cannot continue.

It tells you why it stopped. Possible reasons include:

- Your arnebia reserve would be reached.
- You have no protection runes left.
- There is nothing left to make.
- No more shards are available from the storehouse or Shard Broker.
- The Gem Craftsman fails to make anything for three rounds in a row, even though there are still combinations available.

From level 2, the shards a failed combine leaves are kept for the +20% on the next combines, including those of the same batch. They become gems only at the level you asked for, or when nothing else can be done with them.

Nothing is spent until the craftsman's page names the gem being made. If the game makes nothing of a batch, the Gem Maker asks for half as many before giving up on it.

A round that produces nothing because the game responds too slowly or the menu fails to open is retried. It does not count as a failed crafting round.

### Gem Breaker

Open **Tools, Gem Breaker** or press **Ctrl+Shift+B**. It uses the Gem Craftsman's **break into shards**. Breaking can't be undone, so nothing is ticked at first, the window shows what would go, and **Start** asks once more.

A gem breaks into 3 gems of the level below, for free, and a Level 1 gem into 3 Level 1 shards. So a Level 2 gem ends up as 9 shards and a Level 3 gem as 27. That is less than it took to make them.

- **Gems to break**: the colours that may be broken.
- **Highest gem level to break**: gems above it are left alone. It starts at 2, so the gems you put in your equipment are safe until you raise it. Gems at or below it are broken all the way down.
- **Break down to**: shards, or gems of a level you choose.
- **Keep at least**: how many gems of each colour and level stay.
- **Enhance Crystals**: Weapon and Equipment crystals have their own boxes, their own highest level and their own number to keep, off at first. They turn straight into shards and cost arnebia, as their page says; the arnebia you keep is never spent.
- **Sell shards by the bag manager's rules**: off at first. Does what **Sell shards now** does: gem and crystal shards marked to sell go to the Shard Market, and what you keep or store stays.

What a break leaves can weigh more than what it took: when the game says "overweight", the Gem Breaker asks for fewer. If not even one fits, it sells when that box is ticked and carries on; otherwise, or when nothing sells, it stops with a message.

### Potion Maker

Open **Tools, Potion Maker** or press **Ctrl+Shift+O**. It uses the Pharmacist in a gang base's outer hall: **Make Medicine** turns Bloods and Pelts into a batch of 50 (or 45) potions for a fee in arnebia (lower in your own gang), and **Fuse Medicine** turns 5 potions of a size into 1 of the next for free (Small to Medium to Large, red and blue, for you and for pets), up to 100 at a time.

- **Potions** and **Pet potions**: how many of each to have in the bag. 0 means it isn't made. The window shows how many you have now.
- **Make them** (Medium and Large potions): from Small ones, fused up, or each from its own recipe. Fusing is usually cheaper: 25 Small Red Potions (one Lesser Blood and half a fee) make 1 Large one.
- **Fuse spare potions up to**: after making, fuse what is over your numbers up to Medium or Large, keeping at least the Small and Medium ones you say.
- **Pharmacist**: your own gang's, or another gang's by its name. Arnebia below your reserve is never spent, and each fee is read on the Pharmacist's page before anything is paid.
- **Take them from**: missing Bloods and Pelts come from only the bag, the town storehouse, the market, or the storehouse and then the market.
- **Most gold coins a piece**: for each material, the most the market may charge. The cheapest lots are always bought first; with 0 any price is fine, still cheapest first. **Most gold coins to spend on materials in one run** caps the whole buy. When you start with the market among the places to take materials from and a material the plan needs has no price, the bot names those materials and asks first: a material without a price is bought at any price.

- **Put the potions made into the town storehouse**: then it works a bagful at a time: it fills the bag with Bloods and Pelts up to its full mark (Character settings, the bag's full mark), makes and fuses, puts the potions in the storehouse and goes again until your numbers are there. Your numbers then count what the storehouse holds too, and the potions you had in the bag before stay in the bag. Making and fusing still work when the bag is over its full mark: only the materials brought in are held to it.

**Check only** walks to the Pharmacist, reads the real fees and says what it would make, fuse and buy, without spending anything.

### Craft equipment

Open **Tools, Craft equipment** or press **Ctrl+Shift+Q**. It crafts a list of equipment pieces at the **Equipment Maker** in a gang base's outer hall (your own gang's, or another gang's by its name) or at the nearest city's blacksmith. Every gang has its own fees, lower than a city's for its members and its allies (another gang's may not be), so the gang is the default; the city is used when the gang's can't be reached.

- **List**: choose the level (30 to 100), the class, the piece and the quality of the recipe, how many (0: as many as there are materials for), and **Add to the list**. The list is crafted from top to bottom; change a line's number, move it up or down, or take it off. The materials one piece needs are shown with what your bag had at the last scan.
- **Quality of the recipe**: a sophisticated, perfect or rare recipe always makes that grade; a normal one makes any grade, crude to legendary, which is how players hunt for a legendary piece.
- **Materials**: take what is missing out of the town storehouse, buy what is still missing at the market (cheapest lots first, never above the most a piece you set for that material, and never above the run's gold limit), or both. When the bag runs out the bot brings another bagful and goes on. When the list is done (not when you stop it), the materials that came into the bag during the run and weren't used go back into the storehouse, if taking them out of it is ticked (if it is full they stay in the bag).
- **Each piece**: throw away the grades you tick as they come; **Keep a piece with a bonus** keeps any piece with a bonus, whatever its grade (a piece whose bonus the game didn't tell is kept too, never thrown blind); put the pieces kept into the town storehouse. **End a line** when one of the grades you tick comes (for a normal recipe), and, if you want, **stop the whole run** when a piece with a bonus comes. Otherwise a piece with a bonus is said and the list goes on (kept when **Keep a piece with a bonus** is ticked); the summary at the end names each one.
- Arnebia below your reserve is never spent. Each fee is read on the artisan's own page before anything is spent, the materials are checked in the bag before confirming, and only pieces crafted in this run are ever thrown away or stored.

The bot walks the artisan's menus by their commands, not by their words. Recipes it hasn't read in the game yet come from a player's notes; at the artisan it finds them by their materials and remembers the game's own (in `profiles\_learned_craft_recipes.json`).

A price typed in the box counts as soon as you start, save or choose another material, without pressing **Set that price** (a typed 0 takes no price off: use **Set that price** for that). When you start with **Buy what is still missing at the market** ticked and some material has no price, the bot names those materials and asks first: a material without a price is bought at any price, cheapest lots first.

**Check only** walks to the artisan, reads each line's fee and says how many pieces the bag makes, without crafting or buying anything.

### Equipment Enhancer

Open **Tools, Equipment Enhancer** or press **Ctrl+Shift+E**.

The Equipment Enhancer improves your equipment to the level you choose, up to a maximum of **+12**. It uses protection runes during enhancement.

The tool also makes Enhance Crystals from crystal shards. It can get those shards from your storehouse or buy them from the Shard Broker.

The Forger enhances only pieces in your **bag**: it answers "The equipment you are wearing cannot be enhanced" to a piece you wear, and spends nothing. So the **Equipment to enhance** list shows the gear that was in your bag at the last scan (the profile window's Scan button); a note above the list says when there is no scan yet, when the bag held nothing to enhance, and when a choice you made earlier is no longer offered. Such a choice stays in the list, marked "chosen before", until you untick it. Take a worn piece off before you scan, and scan again after you buy or find one.

It enhances the piece with exactly the name you ticked, the one in your bag, found by its own number in the Forger's list (never by its name, as a worn piece can read nearly the same). Pieces of that name in the bag that are the same in quality and level are all enhanced, one after the other, and the bot says when it starts the next one. So a spare copy you keep in the bag is enhanced too, with the crystals, arnebia and protection runes that costs: put it in the storehouse first to keep it as it is. A piece you wear, or one that comes into the bag after the job has taken up that name, is never touched. The game doesn't show the gems in a piece there, so pieces that differ only in their gems count as alike. A piece given up after too many failures in a row ends that name: its copies are not tried.

When a run stops before your goal (you stop it, something runs out, or a piece is given up after too many failures), the bot remembers, for that character, the pieces it had taken up. The next run goes on with exactly those, the most advanced first, even though their levels now differ. While one of them, in your bag or on you, is still below the goal, another piece of that name is left as it is. If the ones left are worn, take them off first. They are forgotten once they have all reached the goal, or by a run with another goal or without that name ticked.

Otherwise, if the pieces in the bag differ, those that have already reached the level you asked for are set aside first: the ones left below it are enhanced only if they are all the same (a +12 and a +3, with +12 as the goal: the +3). If the ones left below it differ, or the game doesn't say which they are, none is touched and the bot says so. If the only piece of that name is one you wear, or a broken one, nothing is touched and the bot says to take it off first. If the game still refuses a piece because it is worn, the bot says it, spends nothing, and goes on to the next piece.

Before enhancement begins, it prepares an initial stock of Enhance Crystals. It also prepares a fixed number of additional crystals whenever the current stock runs out.

### Hunting bounties

Open **Tools, Hunting bounties** after your character has landed the killing blow on a boss. Each officer pays for bosses of his own, so tick the officers you want: Guard Captain Suke, Chancellor Bren, General Paul, or Colonel Demar. The bot visits them from nearest to farthest and tells you what each one answered. **Check only** walks there and reads the menus without collecting.

This is not a daily chore, so you can run it whenever you have something to collect. In a script, use `bounties` or `bounties check`.

### Construction scanner

**Tools, Construction scanner** shows how far your gang's constructions are: the Magic Cannon and Supply Camp being built, and the Crystal Turret and Wall barricade of each of your gang's own highlands. **Scan the constructions** visits each one without repairing or building anything. Open the window again afterwards to read the result, the least complete first. The window shows everything. What you publish shows only what is under 100%.

**Include highlands taken from other gangs**: tick this to also scan the highlands your gang took from other gangs. It is off by default. Daily chores repair only your gang's own highlands unless you tick **Also repair highlands taken from other gangs** there.

**Publish as**: three checkboxes, **Gang announcement**, **Broadcast (with a sound)** and **System message**. Tick one or several; the announcement is ticked at first, and your ticks are kept for all your characters. They are sent one after the other. If one of them fails or the game doesn't confirm it, the log says which went out, which weren't confirmed and which weren't sent, so that you don't send one twice. **Publish** with none ticked asks you to tick one and sends nothing.

**Publish when the scan finishes, without asking**: tick this to publish the report as soon as the scan is done, in every way ticked under **Publish as**. It sends nothing if everything is at 100%, and leaves out each way whose report hasn't changed since you last sent it that way.

**Highlands first**: tick this to list every highland entry first, the least complete first, and then the Magic Cannon and Supply Camp, the least complete first. Unticked, everything is listed by how complete it is. It changes the report in the window, what Copy gives, what is published and schedules, not the order the bot walks in. It is off by default. When that order differs from the order by percentage, the published report starts with "Gang constructions, highlands first" instead of "Gang constructions, least complete first".

The report is kept once for the whole PC, and your characters may be in different gangs, so a character publishes only the report it read itself. The window says who read the last one; to publish it with another character, scan with that character first (a script's `publish=` stops the same way). Copy works with any report.

**Copy** puts the report on the clipboard. A gang elder can also **Publish** it. The bot always asks first, naming every way it will go out and showing the text of each. A new announcement replaces only the older reports published by the same character, never another elder's.

A report goes whole, up to the game's own limit of 1000 characters, which fits every camp and highland a gang can have. Beyond that it would end with "and 2 more" (or how many places were left out).

Tick **Put each highland on its own line** to publish a gang announcement as a list: the title first, then a line for each camp and each highland, with a highland's turret and wall together ("highland 80: turret 95.0%, wall 98.0%"). The setting is kept for all your characters and also applies to a scheduled announcement. A script can choose for one line with `lines=yes` or `lines=no` after `publish=announcement` or `auto=announcement`. A broadcast and a system message turn a line break into a space, so they are always one line. The game's agent must be up to date; if it is too old, the announcement goes out as one line and the log says so.

To do this automatically, open **Run, Schedules**, go to the **Tools** tab and add one of the three "scanning the constructions" tasks for your elder. At the set time the bot scans and publishes without asking. It publishes nothing when everything is at 100%, or when the report is the same as the last one this character sent that way. A place the bot couldn't read is never counted as finished: the report says how many, and when everything that was read is at 100% but some places are missing, nothing is published.

In a script, use `construction_scan`, `construction_scan publish=broadcast` to send the last report, or `construction_scan auto=broadcast` to scan and send it if there is something new. The kinds are `announcement`, `broadcast` and `system`; give several with commas and no space, such as `publish=announcement,system`. Add `taken=yes` to also scan highlands taken from other gangs, or `taken=no` to skip them, and `highlands_first=yes` or `highlands_first=no` for the order of the report. Without them, the checkboxes in the window decide. Schedules follow the checkboxes **Highlands first**, **Put each highland on its own line** and **Include highlands taken from other gangs** too; each scheduled task keeps its own way of publishing.

### Daily chores

Open **Tools, Daily chores** or press **Ctrl+Shift+D**.

Daily chores handles tasks that each character can complete once per game day. The game's day starts at **00:00 GMT**.

Uncle Farmer keeps a record of completed chores. This prevents it from repeating a donation or another daily task if you run the tool again.

A chore is written down only once the game has answered. A menu that doesn't come is asked for again, 3 asks in all; if it still doesn't, or the game refuses, the chore stays due and is tried again at the next run (at the start of plans and scripts, 3 times a game day at most: see **A chore that can't finish** below). Contribution Chests, pet rebirths and builds are counted as they are made, so a run cut short by Stop, a death or a lost game never makes more than you set, and raising a number later the same day lets the next run make the rest. A chore that runs on past 00:00 GMT is not written down, so the new day's is still due. On the **City** and **Gang** tabs, pet rebirths, Contribution Chests and construction builds each have one list: **None**, **1 a day** or **2 a day**. The settings of a chore that is off or set to **None** are greyed, and keep their values.

The chores run in this order: bank, pet rebirth, Contribution Chests, construction, turret firing, Animal Shed, gang donation, secret room. The donation comes after construction and feeding, so the arnebia they pay counts for it.

**Bank**

Collects the income on your deposit and the daily income of each of your Value Product cards, at the nearest bank. It never deposits or withdraws anything.

The bot says what reached your bag. The bank is written down as done only when the game has answered each thing asked for: money arrived, or the game said there is nothing more today. If nothing arrives and the game says nothing, the bot says so, and the bank stays due for the next run.

**Pet rebirth**

Uses the free daily rebirths for the pet you choose: choose how many a day in **Free rebirths a day**. A rebirth re-rolls the pet's assets at random, so they can come out lower than before.

**Stop when the pet's assets reach** is empty unless you type a number. Left empty, nothing changes. With a number, the bot reads the assets on the pet's page before every rebirth and makes none once they have reached it. When the assets can't be read, it makes none either, and the chore stays due. Once the pet is there, the chore is over for the day; raising or emptying the number, or choosing another pet, makes it due again.

The number of free rebirths you set counts those the bot made that day, one cut short by Stop, a death or a lost game included; those you make by hand are not counted. When your number is already used, it presses nothing and says so. A rebirth counts only when the pet's page then shows one fewer free rebirth.

The pet name found during the character scan should work, although the Pet Trainer may use a slightly different name for the same pet. For example, the character scan may identify a pet as **Eagle**, while the Pet Trainer calls it **Wild Eagle**. What you chose is matched against the pet's full name first, then the name you gave it, then its kind. A pet picked in the list is the one taken. A rebirth can't be undone, so when more than one of your pets answers what you typed, or two are listed alike, none is rebirthed: the bot says so and lists your pets. Give the pet a name of its own in the game, or type its full name (**Wild Eagle**, **Frog bob**). When only one pet answers, it needs no name of its own.

Uncle Farmer never spends diamonds on pet rebirths.

**Contribution Chests**

The bot goes to Guard Captain Suke on Tuneful Wetland and exchanges contribution for Contribution Chests. This is the contribution earned at the top level, not the gang contribution used in the gang. Each chest costs 5,000, and the game allows two a day. It is **None** until you choose **1 a day** or **2 a day** on the **City** tab. When a confirmed exchange shows no chest in the bag, the bot reads your Contribution again. If nothing was spent (the game refused it, say because your bag is too heavy), the exchange isn't counted, and the chore stays due. If it was spent, or can't be read, it counts toward your number for the day even though the chest is slow: the bot says it saw no chest, and never exchanges an extra one.

**Gang**

Gang chores include the daily donation and daily construction.

For the donation, you can choose:

- 10,000 arnebia.
- 20,000 arnebia.
- 20 diamonds.

Arnebia donations still respect your reserve. **Check only** says when the reserve would stop one.

A donation is written down only when the game thanks you for it, when the arnebia has left your bag, or when the game says you have already donated today. If the game doesn't ask you to confirm, the bot asks again, 3 asks in all. Without an answer, or when the chosen amount isn't on the list, the donation stays due and the bot says why.

The game allows two construction jobs per day. Building and repairing share this same daily limit.

Construction does not cost anything. Each completed job gives gang contribution and gang points. It can also give arnebia, depending on your rank: a general receives 3,000 gang contribution, 3,000 gang points and 6,000 arnebia for a job, and a soldier receives no arnebia.

Choose **None**, **1 a day** or **2 a day** builds and tick the places the bot may use. A job counts only when its arnebia arrives or the game says you built there today (a higher completeness alone proves nothing, as other members build there too). Where your rank earns no arnebia, the bot speaks to the same place again, and builds there again if it still offers it (the game takes one job a day at each place), until the game says so. A place that doesn't answer, offers nothing to build or repair, or refuses, leaves construction due for the next run; so does a highland that won't let you in, and the bot goes on to the next highland. It goes through the places in this order and stops once the day's builds are made:

1. **Gang highlands, under 100%:** It goes through every highland of your gang listed under **Occupied Highlands**, so there is no number to type, and repairs a Crystal Turret or Wall barricade that is damaged. It returns through the Teleportation circle. Each of the two takes one repair a day, in whichever highland.
2. **Magic Cannon:** if your gang is building one.
3. **Supply Camp:** if your gang is building one.
4. **East and West posts:** Each Magic Cannon or Supply Camp under construction closes one of them. With none under way, both are open.
5. **Gang highlands, at 100%:** The game accepts and rewards these repairs too, so they use whatever builds are left.

**Build first** says which go first. **Damaged highlands**, the choice unless you change it, keeps the order above. **Posts and camps** moves the Magic Cannon, the Supply Camp and the posts before the damaged highlands; the highlands at 100% stay last.

The highlands are your gang's own. Tick **Also repair highlands taken from other gangs** to repair those too. It is off by default, and it needs the highlands ticked as well.

If you press Stop while the character is inside a highland, it stays there and the bot says so. The Teleportation circle there leads back to your gang's main mansion, and a later run or travel leaves by it.

On the day a character joins a gang, the game allows neither donating nor building, so the bot leaves both for the next day.

**Animal Shed**

Feeds your gang's breed beast once per day.

This gives:

- 500 gang contribution.
- 500 gang points.
- 2,000 arnebia.

The feed is written down when its arnebia arrives or the game says you have fed today. Otherwise the bot asks the Animal Shed again, 3 asks in all, and the feed stays due for the next run.

Feeding the beast is separate from the two daily construction jobs.

**Turret firing: the daily shot**

A character can be the keeper of a highland's Crystal Turret. The game also calls this the turret administrator. Each turret can fire once a game day. One character can keep several turrets, and each one fires once.

Set this up on the **Turret firing** tab:

- Tick **Fire each turret once a game day**.
- In **Highlands where this character is the turret administrator**, add the highlands' numbers. For example, add 80 for highland 80. This can be one of our gang's own highlands, or one our gang occupies from another gang.
- Choose what to aim at: **Our gang's area**, or **Other gangs' highlands**.

While **Fire each turret once a game day** is unticked, the rest of the tab is greyed; what you set is kept.

**Our gang's area**

Choose the main mansion, the mining area, the lake or the herbal garden. A gang has only two of the three production areas (lake, mining area, herbal garden), so choose one your gang has. The game lists the players who are there.

A shot at our gang's area kills the player it hits.

The bot only shoots a player the game marks as a **Foreign player** who **can be bombarded**. It never shoots a player of our own gang, or one the game protects. It shoots the first such player in the list who isn't spared, and says so at once.

**Who to spare** says who is close to you and never shot:

- **Everyone close to me** (the choice unless you change it, for profiles saved before too): your other characters, your team, your trusted players and your friends in the game.
- **Trusted players (Private messages) and my other characters**.
- **My friends in the game and my other characters**.
- **Only the names below**.

Whatever you choose, the names in **Players never to shoot** are spared too. Add there the players you never want shot who aren't covered, such as players from an allied gang.

- **Your other characters** are those with a profile on this computer. They are recognised by the game's number for the character, and by their server; a profile saved without that number is recognised by name.
- **Trusted players** are those listed in Private messages, by name or number. An entry with a server, such as Kim@S1, counts on that server (and on any server if the bot doesn't know which one you play on).
- **Friends in the game** are those of the game's own friends list, online or not.
- **Your team** is the team's member list at the time of the shot.

If a list your choice needs can't be read, the turret doesn't fire and the bot says why. This doesn't count as one of the turret's tries: the next chores run tries again. At the start of plans and scripts it is still one of the 3 tries a day of the turret firing chore (see **A chore that can't finish** below); **Tools, Daily chores** always tries.

If nobody can be shot, the bot doesn't fire. It tries again on the next chores run that day (see "When the shots are made" for how many times).

**Other gangs' highlands**

Each entry is a gang's name and one of its highlands, such as "Northwind, highland 7". Type the gang's name exactly as the turret's list of gangs shows it, with the same capital letters: "northwind" doesn't find "Northwind". A shot takes 5% off the part it hits.

- **Part to hit:** the turret, the wall, or whichever of the two is higher. When both are the same, 0% included, it hits the wall.
- **Targets:** the highlands to fire at, in order.
- **Pair with a turret:** a target can be paired with one of your turrets. A turret can have several paired targets, and each target has one turret at most. The target then shows "paired with our turret in highland 80", and the turret shows all its pairs, for example "Highland 80 - paired with: Northwind highland 7, Riverfolk highland 12".
- **Don't fire at a highland at or below this percent:** the bot leaves a target alone once it is at or below this percent. With **Hit the highest**, the limit is checked on the higher part.
- **Fallback highlands:** tried in the order listed when no target can be hit, whatever the reason: at or below the limit, taken by another gang, or a gang or number not found. The limit doesn't apply here.

Each turret fires at the first of these it can hit:

1. The targets paired with it, in list order.
2. The targets with no pair, in list order.
3. The fallback highlands, in list order.

A turret never fires at a target paired with another turret. If every target is paired with another turret and there is no fallback highland, that turret has nothing to fire at: the window says so, and the bot doesn't go there.

In each list, the context menu (Applications key or Shift+F10) has **Add**, **Move up**, **Move down** and **Remove**; Alt+Up and Alt+Down move the selected entry, **Delete** removes it and Ctrl+N adds one (see "Editing lists"). A target or fallback highland that is fired at even when occupied can be turned on or off with Ctrl+Space.

If the number isn't in the list of the gang you named (a mistyped number, or a highland the gang no longer has), the bot skips it. When no highland at all can be hit, the turret's result says why each one was left.

When another gang takes a highland, the game still lists it under the old gang, but adds "Occupied by" and the new gang's name. The bot leaves such a highland alone and says in the log that its owner has changed. To fire at it anyway, tick **Fire at it even when another gang occupies it** when you add it. To change this later, use **Fire even when occupied (on or off)** in the list's context menu. The list then shows "fires even if occupied" after the entry.

**When the shots are made**

If construction is on and visits one of your turrets' highlands to repair, the bot fires there during the same visit. After construction, the bot goes to each listed turret that hasn't fired yet that day.

A turret is written down for the day when the shot is made, when the game says it already fired today, or when the game says this character isn't its keeper. When the game doesn't confirm a shot, the bot tries again on the next run. A second try costs nothing, because the game refuses a second shot.

A turret that doesn't fire (nobody to shoot, a gang or number not found, a menu that doesn't come) is tried on **3 chores runs a game day**, then written down too, with the reason, until the next game day. Nothing tries again by itself: a later chores run has to start (the next plan or script start with "first do the day's chores", or **Start**). **Check only** never counts as a try. A menu that doesn't come is asked for 3 times in all before it counts as one try, and one chores run counts one try at most for each turret, also when construction visits it first.

Saving a change to the firing settings makes the turrets that didn't fire today due again: the next chores run tries them. **Check only** also looks again at them, without firing.

The result names every listed turret and what happened to it. "every turret has fired today" is only said when each of them did fire. The **When** page lists each turret's result, and those still to be tried.

**Check only** opens each turret's Fire menu and says what it would hit, but never fires.

**The secret room: what it is used for**

The **Secret room** list at the top of the **Secret room** page of Daily chores says what the room is for, and the sharing and practice settings that use doesn't need are greyed (the room and the assistant stay, as practising when the potions run out uses them too):

- **Don't use the room**
- **Share arnebia only**
- **Practise only**
- **Practise and share arnebia**

The bot takes the highest level room the character can enter, and among those: the fullest to share, so that there is someone to share with; the emptiest to practise, for the best drop; and for both, the least crowded one that still has someone. It gets off its fusion beast on entering, so that the fusion is not spent in there.

**Secret room: sharing arnebia**

The secret room allows players to share arnebia. Sharing is available once during each half-hour period, at :00 and :30. You can do this five times per day, and both players receive arnebia.

Uncle Farmer handles the timing by entering shortly before the half-hour mark. For example, it may enter at 10:28, share, wait until 10:30, share again, and then leave.

While farming, the bot can handle this automatically, when the room is used to share and **While farming, go and share just before each half hour, then come back** is ticked. It leaves the farming area a few minutes before a half-hour sharing opportunity that has not yet been completed, goes to an instructor in town, shares, waits in the room for the half hour to start, shares again, and walks back to the farm. The default is 10 minutes before, the way there included, and it waits in the room for up to as long. Time in the room uses drop time. It continues until all five daily shares are completed.

It tries to share with the players whose names you have entered first. If none of them are available, it can share with someone else in the room. A player who has just received a share cannot receive another for about a quarter of an hour: the bot then tries the next one. With nobody to share with, the bot stays and looks at the list again every two minutes, then tries once more as the half hour starts. The game lets you into a room 8 times a day, so after two trips from the farm in a row that shared nothing, it says so and makes no trip for two hours.

A share counts only when the game confirms it; when the game says this half hour has had its share, nothing is counted. The bot says aloud what became of each share, and when it starts waiting. When the game gives no entry any more that day, it stops going. A daily visit with no practice asked is not made when there is nothing left to share.

**Practising in the secret room**

Practising is chosen with the **Secret room** list, with or without sharing, and lasts the minutes of **Practise for (minutes; time inside uses drop time)**, once a day: later runs of the daily chores only share. The **Room** and **Assistant** settings are also used when practising for want of potions. A room name may be typed as the game shows it. An assistant, summoned from the Secret room Manager, kills monsters for you. Your character can walk in the room but cannot attack, so no potions are needed there. Time spent in the room counts against your daily drop time in public areas.

While the bot is in the room, practising or waiting for the next half hour, it looks after it:

- **Full bag:** at the level set in **The bag is full at**, it throws away what Bag and supplies says (and the equipment of the ticked rarities), then puts the **Store** list away at the room's own storehouse, the Ansible Space-Time Storehouse. Only what is on the **Store** list goes in, and nothing is ever sold in there. If the bag is still full while practising, **When the bag is full** decides: **Go somewhere safe and stop** ends the practice and leaves the room; **Sell and store by these lists, then come back** goes to town and, while there is still an entry, practice time and drop time, goes back into a room and summons the assistant again; **Keep farming, just tell me** says it once and goes on practising. A visit that only waits to share leaves a full bag to the farm, which deals with it once it is back. Close to a server restart, the bot makes no town trip from the room.
- **Corpses:** with **Harvest the monsters we kill with the learned Draw Blood, Skinning or Cut Flesh** ticked (Character → Settings → Fighting), the bot harvests every fresh corpse it can reach in the room, those left by your assistant and by other players' assistants, while your Vitality lasts and down to the Vitality you keep. With **Walk up to corpses further off** it walks up to them, up to 20 steps away; without it, only those beside you are harvested.
- **Nothing is fought:** you cannot attack there, so monsters that hit you do not stop a walk; hurt, the bot drinks a red potion if one is left. A walk that stays stuck in the room is left after a few steps aside; no exit and no hearthstone is used to get out of it.
- **Private messages:** a trusted player's commands are obeyed within seconds, not after the visit (a corpse being walked to is finished first). `home` leaves the room and ends the run. `come` leaves for that player, or, when the player is already beside you in the room, stays there. A `wait` logs out; the assistant and the entry are probably lost then (not tried yet).
- **Stop:** pressing **Stop** hands the character back to you where it is, in the room: the bot says that the assistant keeps going and the drop time runs. If Daily chores run while the character is still in there and nothing is left to do in the room, the bot says so and goes out.
- **Other stops:** pause, the farming day's stop time and, while practising or waiting to share, the drop time you save and **Stop before the next level** are all heeded (the assistant's kills give experience: practice ends once the drop time is down to what you save, or before the next level). A plan's own stops (time, kills) are not looked at in there.
- **Kills:** as the visit ends, the bot says "secret room: the assistant killed 120 monsters", and keeps the number in the results.

**Out of potions: practise before stopping**

With **Before stopping, practise in the secret room** ticked (Character → Settings → Potions; off by default, and greyed while **Stop when the potions run out** is unticked), running out of potions while farming does not end the run at once. The character goes to the secret room and practises until the day's practice time is used up or the drop time is down to what you save, then the run ends as it would have, with **After farming** included. The room and the assistant are those of the **Secret room** page of Daily chores. Arnebia is shared there only when the **Secret room** list includes sharing; **Practise for** is not used. It never happens in a dungeon or while following a player. When there is no free room, no entry, no practice time or no drop time left, or the server is about to restart, the run stops as usual and says why.

**Check only and automatic chores**

The **Check only** option visits the relevant NPCs and reads their menus. It does not collect rewards, spend money, or enter the secret room. For a chore already done that day it says so, as Start would leave it.

You can also enable **At the start of every plan or script run, first do the day's chores not done yet** (the **When** page). When enabled, Uncle Farmer performs, at the start of each plan or script run, the chores not yet done that game day, even for a script with no `farm` line. If the character dies during them they go on, and after three deaths the run goes on without them. A server restart due within minutes is waited for first. A run started from a Tools window, and a **Check only**, don't do them.

**A chore that can't finish.** At the start of plans and scripts (this box, or a Daily chores step of the Before farming list), a chore that couldn't finish (a menu that didn't come, a bank that said nothing, a construction place that didn't answer, a death on the way) is tried 3 times a game day at most, one try a start at most, then left until the next game day. **Tools, Daily chores** always tries it, and so does a `chores` line of your own script. Changing that chore's settings (a pet's name, say) starts its tries over. A try that walked nowhere (not enough above your arnebia reserve, this half hour's secret room share already made) isn't counted.

**The stop time and a refused start.** A daily stop time that comes while chores are under way lets them finish, then the run stops without farming; 30 minutes past the stop time they are stopped all the same, and the bot says so. Practising in the secret room is the exception: it spends drop time and gives experience, so it ends at the stop time itself. A plan or script refused at its start (the stop time has passed, the drop time is used up, or the next level is too close) still does the day's chores first, if it does them at its start (this box, or a Daily chores step of the Before farming list). It doesn't practise in the secret room then (that spends drop time and gives experience), and with the next level near it doesn't go into the room at all, even to share. Nor does it when the start is refused for the drop time you save (a share spends that time too). Nothing else of the run happens.

You can run daily chores from a script with these commands:

```text
chores
chores check
chores only=bank,donation
```

The first command runs the available chores. The second checks what the bot would do without performing the tasks. The third runs only the bank and donation chores. `only=` must name at least one chore, with no space after the `=`: a line with an empty `only=` is refused.


### Gathering

Open **Tools, Gathering** or press **Ctrl+Shift+F**.

Gathering lets your character fish, mine, or collect herbs. Your character can learn one of these three gathering skills from the gang's Guru Elder or Master Pepper.

The Gathering window shows which skill was detected during the last character scan and its current rank, from **Newbie** to **Grand Master**.

#### Where to gather

Uncle Farmer checks gang gathering areas first, then moves on to places in the open world.

**Gang gathering areas**

Gang areas usually provide better gathering results than open-world locations. Their yield depends on the area's level and saturation.

The available areas are:

- Lake for fishing.
- Mining Area for mining.
- Herbal Garden for collecting herbs.

On the **Gangs** tab, add the gangs you want to visit and arrange them in the order you prefer.

You can add your own gang with **Add our own gang**. To add another gang, use **Add a gang by name** and enter its name. This is useful if you gather in a friend's or allied gang.

To change the order or take a gang off the list, select it and open its menu (**Applications** key, **Shift+F10**, or right-click): **Move up**, **Move down**, and **Remove**. **Delete** also removes it, Alt+Up and Alt+Down move it, and Ctrl+N adds a gang by its name.

Uncle Farmer visits each gang in the order listed. For another gang, it first finds the gang through the Gang Entrance's **Allied gangs** list, then **All gangs**, which takes it straight into that gang's outer hall. It then talks to the entrance to check the gathering area for your skill. An area dearer than your limit is left for the rest of the day; raising the limit lifts that.

Before entering, the bot checks the area's level, saturation, and entry fee. It enters only if the fee is within your configured limit and paying it would not use your arnebia reserve.

You can also set a minimum saturation on the **Gangs** tab. An area under it is skipped, and the bot can look at it again on a later run that day.

Each gang's gathering area can be visited once per game day.

The game automatically sends your character outside after 30 minutes. Uncle Farmer then moves on to the next gang.

Because the game does not allow you to leave and resume the same gathering session, the bot sells your collected items before entering each gang area.

If a run starts while your character is already inside a gang's gathering area (you started the bot
there, or the game was opened again after a disconnection), Uncle Farmer gathers there until the
session ends instead of walking away, then goes on with the rest of the run.

**Open-world gathering places**

After checking the gang areas, Uncle Farmer can gather at one of your saved places or at a known gathering location in the game.

To add your own location:

1. Travel to the exact spot where you normally fish, mine, or collect herbs.
2. Open the Gathering window.
3. Press **Add where I stand**.

Uncle Farmer saves that exact position and returns to it when gathering there.

To rename or remove a saved place, select it in **Your places** and open its menu (**Applications** key, **Shift+F10**, or right-click). Double-clicking a place or pressing **Enter** or **F2** also renames it, **Delete** removes it, and Ctrl+N adds the place where you stand.

You can also choose **The best for this character**. The bot then selects the highest-level gathering area where the monsters are no more than a few levels above your character. The default level difference is five.

If the game refuses to start gathering at a particular location, Uncle Farmer remembers that place and skips it until your gathering skill rank increases. A place you chose in **Place** or added yourself is tried once more at the start of each run, but never again in the same run: when it refuses, the bot goes on to another place, and ends the gathering, saying so, when none is left. If the way to the place you chose in **Place** can't be walked, the bot says so and gathers nowhere else, so that it never goes off to a place you didn't pick.

#### Starting and continuing gathering

Uncle Farmer starts gathering in the same way you would manually:

1. Open the backpack's **Profession skills** panel.
2. Press **Right Ctrl** on the gathering skill.
3. Choose **Start**.
4. Choose **Confirm**.

Once started, the game gathers automatically every two seconds. This continues until gathering is stopped or another skill or item is used.

Any action or fight key stops gathering, and so does Right Ctrl on the skill while it is going: the
game then asks nothing. So Uncle Farmer never presses anything on a skill that is still gathering,
presses once more when its press stopped it, and starts gathering again right after a potion, a
pet's command or a fight of its own, instead of waiting for the gathering to go quiet.

In a gang gathering area, the bot lets the game handle gathering for the full 30-minute session.

In an open-world area, monsters can appear and attack your character. Uncle Farmer protects you throughout the session. It uses potions and healing skills, fights monsters that attack, returns to the saved gathering position, and starts gathering again.

#### Checking your bag before leaving

Before travelling to a gathering area, Uncle Farmer checks how much free space remains in your bag.

If there is less than 1,000 space available, it considers the bag too full to begin gathering.

A remaining space of 900 to 1,000 is considered safe. You can configure the selling behavior on the **Selling** tab.

If the bag is too full, the bot tells you and sells items first if selling is enabled. It only leaves once enough space is available.

**Put it in the Storehouse instead of selling it** (Selling tab) takes what the run gathered to the
nearest storehouse wherever the bot would sell it: before a gang's area, when the bag is full
outside, and at the end. What the storehouse won't take stays in the bag; nothing is sold instead.
**Always sell the gathering before going outside** follows it: with the Storehouse box ticked, it puts the gathering in the storehouse before going outside, and doesn't sell it.

This check is especially important for gang gathering areas. The bot cannot leave during the 30-minute session to sell items and then resume gathering.

#### Selling gathered items

Enable **Always sell the gathering before going outside** on the **Selling** tab to sell the gang
collection and check your bag before travelling to an outside gathering spot (with the Storehouse
box ticked it stores it instead of selling it). If a sale leaves
items behind, the bot retries while it can sell more. Outside gathering stops if the sale cannot
be completed. This option works even when the regular selling checkbox is off.

When your bag becomes full while gathering outside a gang area, Uncle Farmer travels to the nearest suitable buyer:

- Aquaculture Buyer for fish.
- Ore Buyer for mining materials.
- Herb Buyer for herbs.

It sells the items and returns to the gathering location. Depending on your settings, it can stop instead of returning.

The bot sells what the buyer accepts except items protected by your **Bag and supplies** settings. This includes items marked **Keep** and quantities you have chosen to keep. An item only shown in Keep because you never sorted it is not marked: with the box described next unticked (as it is until you tick it), it is sold like any other. To protect it, move it out of Keep and back, or add it by name with **Add an item**.

**Items with no rule: touch only what this run picked up** (Advanced settings, Other; off until you tick it) decides what happens to such an item. With it ticked, Uncle Farmer sells and stores only what the run gathered: an item you never set a rule for that was already in the bag when the run began stays there, however much of it there is, and so does the part of an item you bought or took out of the storehouse during the run. Items are told apart by the game's own item number, not by name, so a stack that grows counts only its new part. Whatever stays is said once, with how to change it: give the item a **Sell** or **Store** rule in **Bag and supplies** (a rule you chose is never limited), or untick the box to sell and store the whole bag as before. If the game doesn't send the bag at that moment, the bot cannot tell what the run picked up: it says so and sells or stores only the items you chose a rule for that time.

A run keeps its own start of the bag. A plan or script carried on after a lost game or after Uncle Farmer was closed, and a character chain's Gathering opened again after a lost game, are the same run and keep it. A run you stop and start again begins from the bag as it is then, so what the first run gathered and did not sell counts as there before the new run: give those items a **Sell** rule once, or untick the box. If a bag full of such items leaves too little room, the run ends with "the bag is full" instead of selling them.

It also sells what it gathered once more when the gathering job ends.

#### When gathering stops

Gathering stops when your character runs out of Vitality for the day or when the configured time limit is reached.

Uncle Farmer never spends diamonds to refill Vitality.

For open-world gathering, you can also use **Stop when Vitality is down to** on the **When to stop** tab.

This setting tells the bot how much Vitality to save for later. It reads your current Vitality from the character sheet while gathering and will not start another trip if your Vitality is already at or below the selected amount.

#### What the report says

The report at the end of a run says where Uncle Farmer gathered ("gathered at ...") whenever the game cast the skill there, whatever ended the run: the time, Vitality, a full bag or a move off the spot.

Outside, the bot picks the place from your character's level, read fresh from the character sheet. When the level can't be read it says so, and goes nowhere: that is not a missing place, so don't add one. Try again.

In the farming spot window, **Only maps for my level** says when no map has monsters for your level and leaves the list as it was.

#### Check only and selling manually

The **Check only** option reads the gang gathering area's entrance and tells you where Uncle Farmer would gather. It does not start gathering.

Use **Sell the collection now** in the game's menu in the Games list to sell the fish, ore and herbs in the bag. The bot goes to the buyer for your gathering skill first, then to the buyers for the other goods it recognizes in the bag, wherever they came from (gathered, bought at the market, or got any other way). Whatever the bag manager says to keep is never sold, nor the number you keep of an item: mark there what you want to hold on to. Gathering itself still sells only what it gathers.

In a script, use:

```text
gather
gather check
sell_collection
sell_collection fish
sell_collection all
```

The first command starts gathering and the second checks where the bot would gather. The three sale commands choose the buyer automatically, sell fish only, or visit all three types of buyer.



### Market searcher and buyer

**Tools, Market searcher and buyer** (Ctrl+Shift+K) opens a window for the player market, the
Ansible Space-time Marketplace. It stays open beside the game and has two tabs (Ctrl+Tab
switches): **Search** and **Results**. After each search or refresh the character stays at the
marketplace, so the next search starts at once.

**The market list.** The Search tab lists what is for sale. Choose a category (My list,
All items, or one of the game's 14 categories), then go through the items: each shows how many
lots there are (and how many open soon), how many in all, the cheapest and the usual price, and
how many sellers. Names are shown the way your game's language pack shows them.

The first time, the list is the one Uncle Farmer came with. Press **Refresh the market list**:
the bot walks to the nearest marketplace and reads every category, which takes about a minute or
two. Tick **Also count sellers** to fill the Sellers column too. That looks at every lot's
details, so the first time it takes about ten minutes; every seller seen is remembered, so later
refreshes only look up new lots. Each game server (S1, S2) has its own list.

**Searching.** Press Enter on an item to find all its lots, or choose what to **Search for**.
Only the boxes that kind uses are shown:

- **By item:** every lot of the item picked, or of the names typed in **Or type a name**
  (several: `Lesser Blood | Worthless Blood`; Enter searches). Type a name for anything listed
  after your last refresh.
- **Cheapest first:** the same, in the game's price order. With **Most a unit** set, it stops
  at the first page whose lots all cost more.
- **By seller ID:** every lot those sellers have on sale (several IDs: `1234, 5678`). The bot
  looks at each lot's details to see who sells it, and stops as soon as all 10 lots of each
  seller are found (a player can have at most 10 on sale). Seller IDs you search for are
  remembered in the list.
- **Browse a category:** every lot of the category chosen at the top.

**Pages at most** (Cheapest first and Browse) limits how far a search reads (0 = all). A search
moves you to the **Results** tab. Lots show up there while the bot reads, each put in at its place
by price, so the rows you are on never move away; **Status** says how far it has read, and the
total is spoken when the search ends. **Stop** ends a market job early (a search, a refresh, a buy or a check) and keeps what was found; it never stops a farm or any other run on the game, which the main window's Stop does. Every item you search
for goes into **My list**; **Remember this item** adds one without searching, and **Delete from my list** takes the selected item off (with the most a unit it was remembered with). My list and the seller IDs are the same for every market window: what one window adds or takes off is kept when another window adds or takes off something later.

The category you choose limits the search too: a name typed or an item picked is looked for in that category only (My list lets the bot find the item's own category). The status line says it ("Stone in materials"), so an empty result is understood. Choose All items to look in every category.

**Search my whole list** looks for every item of My list in one go. Each category the items
are in is read once, cheapest first (all goods when an item isn't on the market list), and each
item keeps its own **Most a unit**, the one it was remembered with: a category stops being read
once all its items are past their price. The finds come together in Results, and buying them
keeps each item's own most a unit.

**Buying.** In Results, tick each lot you want with Space, and set **How many of the selected
lot** (equipment is always one). Press **Buy the ticked lots**: one question names the lots, the
items and the gold coins in all, and nothing is bought before you say Yes. Each lot is found again
by its listing number, even after it moved to another page, and costs what you saw: a lot's price
can't change. Lots still in their first hour on display are never bought. **Spending limit**
stops the buying before more would be spent. **Check only** does everything except buying and
says what it would buy, with the same spending limit: it never says that more would be bought than the real purchase would buy.
**Detail of the last buy or check** lists what became of each lot, one line a lot.

Each lot ends as one of: bought, gone (sold or taken back), only N left, still on display, over
your most a unit, over the spending limit, or not bought with the game's own words (for example
not enough gold coins). **Save as CSV** writes the results to a file.

The same work runs from a script: see "The player market" in docs/SCRIPTING.md.

### Buying collection items

**Tools, Buy collection items** (Ctrl+Shift+L) buys collection items at the player market by itself: the fish, ore and herbs gathering brings, which the town's fish, ore and herb buyers take for arnebia.

Choose:

- **Items to buy**: tick them in the list (what the buyers take), or type other names, separated by commas, as the game writes them. A name is a whole name: "Milkfish" never buys a "Flying Fish".
- **Most gold coins a unit**: a lot that costs more is never bought.
- **Items a day, at most**: the game allows 500 a day. The count starts again with the game's day, at 00:00 GMT, and is kept for each character. **Bought today** shows it, and you can correct it (after buying by hand, for instance).
- **Sell all the bag's collection of the kinds bought to the town's buyers when done (except what you keep)**: only when something was bought. It sells all the collection of those kinds that is in the bag (what the run bought and what was already there), but never an item you set to **Keep** in **Bag and supplies**, nor the number you keep of one.
- **When the bag is too heavy**: stop buying, or sell all the bag's collection of the kinds bought to the buyers (except what you keep) and buy on (five times at most).

The bot walks to the nearest marketplace and reads the collections in price order, cheapest first. It buys every lot of your items, all of it or what is left of the day's count, until a lot of your items costs more than your most a unit (every later lot costs as much or more), the day's count is reached, or the list ends. It reads 30 pages of the list at most in one run; when that many are read and the list goes on, it says so (the next run starts again from the cheapest lots). Lots in their first hour on display can't be bought yet, and are passed over. What arrives is counted from the bag.

It stops at once when the game says the day's collection items are all bought, or that there aren't enough gold coins; a lot that can't be had (gone, or new on display) is passed over, and ten in a row end the run. **Check only** buys nothing and says what it would buy.

It is also in the Before and After farming lists, and a script runs it with `buy_collection` (`buy_collection check` to only look).

### Arnebia transfer

**Tools, Arnebia transfer** (Ctrl+Shift+T) moves arnebia from a character made for paying (the
**payer**) to your **main character** of the same account. The game has no way to give arnebia from
one character to another, so it goes through equipment, at a loss you accept:

1. The payer buys a piece of equipment from the Weapon Merchant (or the Armor Merchant), enhances
   it at the Forger with Enhance Crystals it makes from shards (bought at the Shard Broker when the
   bag has none), and puts it in the **Soul Storehouse** of Giant Rock City. Enhancing binds a piece
   to the soul, and the Soul Storehouse is the one place an account's characters share such pieces.
2. The main character takes those pieces out, breaks them down at the Blacksmith (one crystal for
   each enhancement level), breaks the crystals into shards at the Gem Craftsman and sells the
   shards at the Shard Broker.

That is one lap; the bot does lap after lap, one character after the other in the game selected
when it starts (Switch account between them, each logged in with its saved account), until the
payer can't pay for another piece. Then it says what the payer spent, what the main character
received and how much was lost on the way.

In the window:

- **The payer** and **the main character**: two characters of the same account whose account the
  bot knows (log in to each one once by hand). Both must be on the same server: the Soul Storehouse
  is not shared between the two servers, so the transfer doesn't start between an S1 and an S2
  character, and says why.
- **The piece to enhance**: the best weapon for the payer by default, the one of the highest level
  its class can use (from its last scan: Character, Scan now). A level 30 piece takes Level 2
  crystals: it moves about three times more a lap than a level 15 one, and loses a little less.
- **Enhance each piece to**: +1 to +5, +5 by default. Each level gives one crystal back; from +3 a
  failed try takes a level away (and says nothing), so the bot reads the piece's level after each
  try. No rune is ever used: a rune the Forger's page shows ticked is taken off first.
- **Pieces bought in a lap, at most**, and **Arnebia the payer always keeps**. A piece is bought only
  when the arnebia also pays for enhancing it (and the ones already bought), on average.
- **Where the payer's Forger and Gem Craftsman are**, and **the main character's Gem Craftsman**:
  the nearest city's, the character's own gang's (cheaper), or another gang's by name.
- **Each piece, on average** says what one piece costs the payer and what reaches the main character.
- **Where the transfer is** shows what is in hand and the totals so far. **Start the totals again**
  sets the totals back to zero (what is in hand stays and is handed over).

Nothing of the main character's is touched: only the pieces the transfer bought (by their own number
in the bag), the storage numbers that appeared after its own deposits (the Soul Storehouse also lists
every piece your account keeps there; when two new ones of that name appear at once, none is taken for
the transfer's and the bot says so), and the crystals and shards those pieces gave (by count). On the
payer's side, the crystals and shards already in its bag are used first, before any are bought; the
totals count arnebia only.

Until the Forger has taken a piece from the payer once, only one is bought: a piece it refuses (the
class) would be worth 500 at the merchant. Pieces still at +0 when the arnebia runs out stay with the
payer and are finished at the next Start. A payer whose class the bot doesn't know yet (Character,
Scan now) buys nothing until you scan it or choose the piece.

The lap's place is saved after every step, and each action is noted just before its last choice: a
stop in between (Stop, a lost game) is settled from what the bag and the storage show at the next
start, so no piece bought is ever forgotten. **Stop** stops the transfer, between two halves too, and
**Start** carries on where it was. When the merchant says it sells no more for now, the payer goes on
half an hour later (at most four times in a row). While the character whose turn it is can't be logged in
(it is in another game, or another character of the account is on its server), the transfer waits and says
why, up to 15 minutes; then it stops, and **Start** carries on where it was.

The Soul Storehouse has 30 places, your account's own pieces included. When it is full, the bot says so
and the pieces that didn't fit wait in the payer's bag for the next lap; from then on a lap buys no
more pieces than there are free places. Free some places there to move more at once.

## Shard prices

Uncle Farmer keeps track of shard prices so it can estimate how much your collected shards are worth.

### Updating prices manually

To update shard prices through the Uncle Farmer window:

1. Open **Tools**.
2. Select **Update shard prices**.
3. Uncle Farmer travels to the nearest Shard Broker.
4. It reads the current shard prices from the broker's list.
5. It updates the saved prices in `data\shards.json`.

For each shard, Uncle Farmer checks whether the price in the broker's list matches the expected item and is a valid number.

- If the price is valid, the saved price is replaced with the newly read price.
- If the shard is missing or its price cannot be verified, its previous price is kept.
- The log explains which prices were updated and which were left unchanged.

The update only changes verified shard prices. It does not erase the entire price list or modify other data in the file.

### Updating prices with a script

You can also update shard prices by running this script command:

`update_shard_prices`

It performs the same update process: travels to the nearest Shard Broker, reads the current prices, and saves the prices it can verify.

The Tools menu and the script command always read the prices. Only the Before farming and After farming lists skip them while they are less than 8 hours old.

### When Uncle Farmer is updated

An Uncle Farmer release carries its own shard price list, and installing the release puts it in place of the prices your copy saved. The note of when the prices were last read belongs to the list it was written for, so after an update the prices count as not read yet: the next Before farming or After farming list reads them again from the Shard Broker instead of keeping the release's older prices for up to 8 hours.

You can also run **Update shard prices** manually or use the `update_shard_prices` script command at any time to read the current prices from the game.

The saved prices are used by the bag manager and the Results window to estimate the value of collected shards.


## Shops and the Shard Market by index

Uncle Farmer can use item numbers to select entries in certain shop menus. This makes buying and selling faster and helps avoid mistakes when menus contain many items.

This feature is supported by agent version 53 and works with:

- Shard Broker menus for viewing, buying, and selling shards.
- Potion seller menus.

Uncle Farmer already knows how these menus are arranged in each city.

**How menu verification works**

Before selecting an item, the agent reads the menu currently displayed in the game and checks it against the menu layout it expects for that shop and city.

It verifies that:

- The menu contains the expected items.
- The items appear in the expected positions.
- The menu is for the correct action, such as buying or selling.

Only when the menu matches does the agent select an item using its number.

If the menu is different from what the agent expects, it refuses to select anything. This prevents it from accidentally choosing a different item because the menu has changed or the item positions are different.

After a menu has been verified, later selections can use item numbers without reading the entire list again. The agent still checks the full menu to make sure it is safe to continue.

**Other shops**

Shops that do not support indexed selection, such as the grocer, continue to use text-based item selection.

If an unexpected menu appears at the Shard Broker, Uncle Farmer selects nothing rather than risk buying or selling the wrong shard.


## Every other menu

For most game menus that support it, Uncle Farmer uses agent version 55 to select an entry directly by its text.

This applies to ordinary menus where the game presents a list of choices, such as NPC conversations and action menus. It does not replace the special indexed-selection system used by the Shard Broker and potion sellers.

**How direct selection works**

Instead of moving through the menu one entry at a time, the agent finds the requested entry by its text and selects it in a single step.

Before selecting, the agent checks that the menu currently displayed in the game matches what it expects. If the menu has changed or the requested entry is unavailable, it does not make an unsafe selection.

Direct selection also avoids having the game speak every menu entry while Uncle Farmer searches for the right one.

**If direct selection is unavailable**

If the game is using an older agent or the menu cannot be handled by direct selection, Uncle Farmer falls back to moving through the menu with the arrow keys.

It chooses the shortest direction to reach the requested entry. Since game menus wrap around, moving up past the first entry can sometimes be faster than moving down through the entire list.


## Dungeons

Ready for a dungeon run? Uncle Farmer can take your character into a daily dungeon, gather the supplies needed, and fight monsters for the full 15 minutes allowed by the game.

To get started, open **Tools → Dungeons** or press **Ctrl+Shift+G**.

### Which caves can you visit?

There are four caves available:

- **Spider Cave:** For characters at level 40 or higher. Its entrance is at Water Curtained Cave.
- **Scorpion Cave:** For characters at level 60 or higher. Its entrance is at Thousand Miles of Rivers.
- **Bottomless Pit:** For characters at level 80 or higher. Its entrance is at Valley of Luxuriant Forests. This cave hasn't been tested in the game yet: if something goes wrong there, please report it.
- **White Bone Cave:** For characters at level 90 or higher. Its entrance is at Ancient Sealed Land, which the bot reaches by the cable car.

You can enter only one dungeon per character each game day. That means visiting Spider Cave uses up your daily dungeon visit, so you cannot enter Scorpion Cave afterward on the same day.

Once inside, you have 15 minutes to defeat as many monsters as possible.

If the bot or the game was restarted while your character was inside a cave, start the dungeon run again from where you are. Uncle Farmer sees that it is already inside and keeps hunting until the game moves your character out, without leaving to check supplies.

### Choose your cave

Head to the **Caves** tab to choose where your character will go.

Not sure which cave to pick? Leave **The highest cave my level lets in** selected. This is the default option, and Uncle Farmer will choose the highest-level cave your character can enter.

You'll also see whether your character has already used its dungeon visit for the day.

Don't worry about accidentally entering a cave that's too difficult. Uncle Farmer checks your character's level and won't attempt to enter a cave above it. It will tell you if you cannot enter your selected cave.

### Get your supplies ready

Before heading out, make sure your character and pet have enough supplies. You can set the amounts in the **Supplies** tab.

These are the default amounts:

- Pet blue potions: 25
- Pet Rice Rolls: 3
- Your blue potions: 50
- Your red potions: 30

You can customize these amounts to suit your needs.

For potions, Uncle Farmer normally uses the one assigned to your character's hotkey. If no potion is assigned, it chooses the strongest available potion in your bag. You can also select a specific potion yourself. The pet's food row starts at **The character's usual pet food**, which is a Pet Rice Roll; you can choose another food in that row.

Set an amount to `0` if you don't want Uncle Farmer to check or prepare that item.

**What if you're missing supplies?**

No need to visit the shop yourself. Uncle Farmer takes care of the preparation:

1. It checks your bag for the required supplies.
2. If anything is missing, it tries to take those items from your storehouse.
3. If you still don't have enough, it buys the missing items from a shop. Potions are bought only with the arnebia above your reserve (**Character → Bag and supplies → Supplies**, *Never spend arnebia below*); when that is why some are short, the bot says so.

If you're still short after that, Uncle Farmer normally cancels the trip rather than sending your character into the dungeon unprepared.

You can choose to let it go anyway if you prefer.

One thing to remember: pet supplies are checked only when the pet option is enabled in **Character → Settings**.

### What happens during the dungeon run?

Once your supplies are ready, Uncle Farmer travels to the entrance.

**Getting ready at the door**

The 15 minutes start the moment your character is inside, so Uncle Farmer gets everything ready before it selects **Enter the dungeon**:

- It gets off the travel beast, or onto the fusion beast your character fights in.
- It calls your pet, which comes in with you. If the pet can come out within three minutes, Uncle Farmer waits for it at the door. If it needs longer, Uncle Farmer goes in and calls it inside as soon as it can.
- It puts your long buffs up and tops up HP and MP.
- It puts potions back on empty keys. It leaves a paused experience card alone: the game runs it again by itself as your character goes in, so it isn't spent on the walk to the door. A new experience card is started at the first moment inside, so none is spent if the game turns your character away.

When the game puts your character out at the end, a running experience card is paused at once (with **Pause the card while away from the monsters** ticked), not at the next trip or the end of the run.

Then it selects **Enter the dungeon**.

After your character reaches the safe landing area inside, the dungeon run begins at once. Uncle Farmer keeps your character moving and fighting until the visit ends. It won't stop to rest or leave for extra supplies.

**Finding monsters**

Uncle Farmer looks for the nearest monster it can reach within 90 walking steps. If it cannot find one within that distance, it follows its walking loop around the cave.

If your character fights from a distance, it can attack monsters as they come within range while moving. Once the game reports that a monster has been killed, Uncle Farmer moves on to the next target.

Monsters respawn approximately 30 seconds after being killed. They can appear anywhere in the cave, so keep exploring!

**Using your combat skills**

Uncle Farmer weighs each attack by the damage it would do: an area skill counts once for every monster it would hit, so it goes as soon as that beats the best single hit, on two monsters or on one. The setting **Use area skills that give no damage figure (Blizzard, Icicle) on this many monsters close together** applies only to the few area skills whose text gives no damage (the Mage's Blizzard and Icicle): they wait for that many monsters. It changes nothing for the other area skills.

It also checks the actual shape of each skill to work out which monsters it can hit:

- **Arc in front:** Multi Shot, Ice Storm, Fire Surge, and Holy Light Wave.
- **Straight ahead:** Sweep Attack and Flesh Cleave.
- **Ring around your character:** Whirlwind Slash, Frost Nova, and Divine Nova.
- **Area around the landing point:** Blizzard and Skeleton Explosion.

If your character attacks from a distance while moving, Uncle Farmer uses instant skills only. It avoids channeling skills because continuing to walk would interrupt them.

**Why does your character chase monsters farther?**

Dungeon runs use a chase distance of up to 90 steps. Regular farming normally uses 40 steps.

Tests using the actual cave layouts showed that the walking loop made little difference to the results. However, allowing casters to chase monsters up to 90 steps produced approximately 5–13% more kills.

**Taking care of your character and pet**

You don't need to worry about Uncle Farmer stopping for a rest. During the dungeon run, it uses potions instead of resting to keep your character's HP and MP up.

It also keeps your pet out and uses Rice Rolls to maintain its amiability.

If you haven't selected a pet in **Character → Settings**, Uncle Farmer looks after whichever pet is already out when the dungeon visit begins.

Remember, once your character enters the dungeon, it stays there for the full visit. Uncle Farmer won't leave early to restock supplies, empty a full bag, or visit a secret room. The game does not allow you to resume a dungeon visit after leaving.

### Your dungeon kill count

Wondering whether your pet's kills count toward your results? Yes!

Uncle Farmer includes your pet's kills in your character's kill count, just as the game does in its **Monsters Killed** report.

### When the dungeon visit ends

You don't have to watch the clock. After 15 minutes, the game normally moves your character out of the dungeon automatically.

If that doesn't happen for some reason, Uncle Farmer leaves through the game's **Action** menu: the visit is over by then.

### Never out of a dungeon by the bot's own doing

Every dungeon puts you out by itself: its timer, the chest at its end, or the time it allows running
out. Leaving it yourself loses the day's visit. So when Uncle Farmer finds your character in a dungeon
and has somewhere else to go - a run started inside it, a tool, the Before or After farming list, the
end of a run - it doesn't leave. It says "in Nether Cave: not leaving the dungeon by ourselves (the
day's visit would be lost) - farming it until the game moves us out", farms the dungeon (that spends
no drop time, and no trip to town is made for the bag or supplies), and goes on from wherever the game
puts your character. When the dungeon is done and your own treasure chest ("Treasure chest belongs to
...") is there, it opens it to go out, as the game means it.

If the game still hasn't moved your character out after 2 hours, the run stops there, inside, and says
so: leave it yourself.

A wedding hall is never left by the bot either: leaving it through the Action menu loses the gift its
NPC gives at the end of the wedding. The run stops there and says so: take the gift, then start again.

This doesn't apply to **Walk to** (you asked to go), to following a team leader, or to coming to a
player who called. Secret rooms, the gang's areas and events are left as before.

After leaving, it follows your **Where to end** setting. You can choose to:

- Return to the place where the run started (the default).
- Go to a location you selected.
- Return home using a hearthstone.
- Stay where your character is.

### Check before you go

Want to make sure everything is ready before starting? Use the **Check** option.

It tells you which supplies are missing and which cave Uncle Farmer would choose. It does not enter the dungeon or use your daily visit.

**Using scripts**

You can also run the dungeon task through a script:

- `dungeon` — starts the dungeon task.
- `dungeon check` — checks your supplies and selected cave without entering.

You can choose where your character should go after the dungeon by putting `end_at` before the dungeon command in your script.


## Walking

Uncle Farmer has a walking tool that lets you travel to dungeon entrances and locations on the open-world map without starting a farming plan.

Open **Run → Walk to a dungeon or map**, or press **Ctrl+W**.

### Walking to a dungeon entrance

You can select a dungeon whose entrance NPC is known to Uncle Farmer.

An entrance may be a teleport circle or an NPC standing near the cave entrance.

Uncle Farmer walks your character to the entrance. You can also choose to have it open the NPC's menu when it arrives, so you can select the entrance yourself.

### Walking to a map or location

You can select any open-world map that your character can normally walk to and return from.

Closed maps and maps inside dungeons are not included.

You can also specify a particular cell on the selected map if you want to reach a more exact location.

If the walk gets stuck, Uncle Farmer says so, with where your character stopped: it never says you have arrived when you haven't.

**A cell inside a danger zone.** With **Farm inside poison, lava and fire zones when protected** ticked
(Advanced, **Fighting** tab, **Danger zones and Polson Wetland**), **Walk to** can go to a cell inside a
[danger zone](#danger-zones). Only the **Walk to** window goes in: a script's `go` and a private message's
`home` stop at the zone's edge, since nothing would watch the character once they go on. It does so when you
are protected as it starts the last stretch: Poison
Immunity in the Poison Swamp, or any fusion beast that is on (the Swift beast it rides counts) and isn't
about to expire, with more fusion power than the leave line. A beast that costs no fusion power needs no
power. No beast is put on because of the zone. The zone is open for that walk only. If the protection goes
on the way, the bot walks out and stops at the zone's edge. Ending inside, it says where you are and, on a
beast that costs fusion power, about how many minutes it still lasts. Nothing watches once **Walk to** has
ended, so leave the zone yourself before then. Without protection, or with the box off, it stops on the open
ground beside the cell and says why. A cell too far inside to be reached from open ground (the middle of the
swamp) stops the walk with the reason. With the box off, a cell deep inside a zone on another map still
gives "no way".

### Showing the route

Choose **Show the route** to read, in the box below the lists, the route from where you stand to what
you chose, before you press **Go**. It is not a guess: it is worked out by the same calculation the
walk uses, from the same things - the Travel settings of the character you are logged in as, and what
the game says about that character right now. The walk takes the route you read.

What it uses from the game: the teleport stones, the hearthstone and the Arnebia in your bag, and the
teleport skill of a Mage or an Elf. Your settings decide what is used. Stones and the hearthstone are
used only when **Use teleport stones and the hearthstone from the bag in routes and when stuck** is
ticked, the class's teleport skill only when **Use the class's teleport skill (Mage, Elf)** is ticked,
a cable car, a teleport circle or an airship only when its box (**Use cable cars and teleport
circles**, **Use airships**) is ticked and your Arnebia pays its fare (**I'm a VIP** makes them free),
and the walk goes on foot whenever it can if **Walk whenever the maps connect on foot** is ticked. A
ride that needs a higher level than your last character sheet shows is left out too. For a cell in a
[danger zone](#danger-zones), the route also follows the **Farm inside poison, lava and fire zones when
protected** box. From Polson Wetland without Poison Immunity it casts no teleport skill on that ground, as
the walk casts none there: it walks out first and may cast it from the next map.

Under the route it says what it counted and what your settings left out:

- **Counted from your game:** the stones with how many you hold, the hearthstone, the teleport
  skills and the Arnebia the route could use. When there is nothing, it says that nothing changes the route.
- **Not used, because "..." is unticked:** what is in your bag, or what your class can cast, but a
  box above leaves out of the route. The same line names a ride box that is unticked.
- **Walking first:** when that box is ticked and a way on foot was found, the route takes no ride,
  stone or skill, and says it did not look at your bag.
- When it cannot read your bag or your class's teleport skill, it plans without them and says so. A
  hearthstone whose place the bot doesn't know yet is not used, and the route says so.
- When there is no way, it says that, and still tells what it counted: with no Arnebia, for example,
  an airship can leave no way at all.

It reads the game you opened the window for. If another character has come into that game since
(Switch account), the route is that character's, with its own settings, bag and skill, and the first
line says whose it is; **Go** starts nothing until the character you opened the window for is back.
Each press says "Working out the route..." aloud and reads the game in the background, so the window
stays usable if the game is slow to answer; the route appears in the box when it is ready, and the focus
moves to it if you are still on the button you pressed (if you went elsewhere meanwhile, the first line
is read to you and the focus stays where you are; a failure is read the same way). If you ask for another
place meanwhile, the route is worked out for that place and the first one is dropped; if you only change
the place, it says that the place changed and to show the route again. To read your class's teleport skill it asks the game once for the window; a
class that has no teleport skill is not asked, and when the game can't be asked the skills of the
character's last scan stand in for them. If your character is on a ride or changing maps, it
says to wait. In a dungeon or a gang base the
route is the first step, out of it, and says that the rest is planned from where it puts you.

For a dungeon entrance the route goes to the entrance's map, as the walk does, and the last line says
what the walk then does (walk up to the NPC at its cell, or look at each entrance the game marks on
the map for the circle). What only the trip finds out cannot be shown: a ride, a stone or a skill the
game turns you away from (a stone that is still recharging, for example).

During travel, Uncle Farmer uses your fastest available Swift fusion beast, including when passing through towns and areas with monsters.

It does not stop to fight monsters along the way, but it still uses potions to keep your character's HP up.

A Mage or an Elf also casts its teleport skill when that is the shorter way (an Elf's Elven Teleportation to West Sealing Tower lands near White Bone Cave, for example): it gets off the beast to cast, then back on. Untick **Use the class's teleport skill (Mage, Elf)** on the Travel page of Advanced settings to walk instead. A monster attacking right then is fought first, as a hit breaks the cast.

You can press **Pause** to stop the journey.

### The game's follow key

Tick **Follow key walks with the movement keys** under **Character → Settings → Fighting** (unticked by default), and the game's follow key walks your character with your movement keys instead: one press walks to the selected target, two presses follow it. Press a movement key to stop. While you hold Shift, Ctrl or Alt, the walk lets go of its keys and waits, then goes on. The way goes round walls, NPCs and other players, the walk ends when you change maps, and nothing is fought on the way.

It works while Uncle Farmer is open and no bot runs in that game. Otherwise the key does what it always does.

### Polson Wetland and its poison

Polson Wetland's poisoned ground hurts anyone on it, all over the map, with pulses of 45 % of the
maximum HP that can come in bursts, unless they have activated the General talent Poison Immunity or
are on a fusion beast (any kind). Without the talent:

- A trip that would only cross it on the way somewhere else, with another way round (from Giant rock
  City to Underwater World, Crystal Palace or Marion Sea, say, where the shortest way is an airship and
  then the wetland), goes round it when you have no fusion beast to get on.
- A trip through it (the only way to the Underground Water Cave and the sailing port beyond) gets on
  a fusion beast before stepping in and stays on it all the way across, without stopping to fight.
  Your fastest Swift beast goes on first, else your strongest Fierce one, whatever your travel beast
  setting says. If no beast will go on, it waits out a fight that just ended; if there's still none,
  it goes round the wetland when there is another way, and else the run stops before the step in, and
  the log says why. With too little fusion power for the way across (also for a **Walk to** there), it
  waits at the door, off the beast, until there is enough.
- A travel line or a **Walk to** that ends there goes, and says once that Poison Immunity isn't
  activated: every fight there is on foot, in the poison. A **Walk to** gets on a fusion beast (any
  kind) at the door before stepping in, waiting there up to 30 seconds for one that will go on; with
  none it goes in on foot and says so, then gets on one as soon as one will, without using the
  hearthstone for that.
- A beast lost on the way across counts as nothing protecting you (see below).
- Getting unstuck never walks nor pushes into it.
- If the talents can't be read, Poison Immunity counts as off (a refused farm says the talents can't be
  read, instead of asking for a beast).
- Leaving Polson Wetland is never refused. While on it, the bot never swaps the fusion beast that is on
  nor takes it off, and casts no teleport spell from there.

#### Farming Polson Wetland

A farm of it goes in only when something protects you:

- the Poison Immunity talent: everything then works as on any other map; or
- the beast chosen in **Fight as fusion beast**, when it is a usable Fierce beast ("auto" takes your
  strongest one; the game's agent must be recent enough to read the fusion power). A Swift beast
  protects too, but your skills are off on it, so it is never used to farm.

Without either, the farm is refused and said once, and the script or plan goes on with its other
spots. If nothing else could be farmed, the run stops where it is, and a character chain leaves that
character out of this chain (it isn't marked done). A beast on cooldown (just after a dungeon, say) is
not a refusal: the bot waits for it. A beast that expires must last the walk in and back with 3 minutes
to spare; inside, it walks out in time to reach a door with 2 minutes left, with the hearthstone if the
walk is longer than what is left (only with the stones box ticked: see [Danger zones](#danger-zones)).

With a beast, the trip stops at the door (Fertile Wilds, the sailing port or the water cave, on the side you
come from). There, near the door (in a safe zone when there is one), the beast stays off until the fusion power
is back to the go back line (**Go back into a zone when fusion power is back to:**, 100 by default) or more
when the farm is far from a door; then, once it has been quiet for 20 seconds, the beast goes on, red potions
bring HP up to 95 % (without one, being at full HP before the beast is enough) and you go in. Inside, the
fusion power, the beast and the talent are read every few seconds. It walks out to the nearest door to Fertile
Wilds or the sailing port (never into the water cave), beast on, without stopping to fight (only a monster that
blocks the way is fought). With **Close windows the game opens by itself** unticked, a window that comes up on
the way out sends it home with the hearthstone at once, and the window stays for you (with no hearthstone to
use past it, or the stones box unticked, the bot closes that window all the same, and says so). It walks out:

- when the power reaches the leave line (**Leave a zone when fusion power drops to (under 10, at your own
  risk):**, 10 by default), or a higher one far from a door (about 2 per 100 steps, plus 3);
- at the end of each farm line, before a `wait` by message, and at the end of the run (with the
  hearthstone first when the end uses it). An end place inside Polson Wetland is not walked to: the run
  ends where it is if that is in a safe zone, else on a map without monsters. (A keyboard profile applied
  while you stand there never moves you.)

Those two lines are under **Danger zones and Polson Wetland** on Advanced's **Fighting** tab. Polson Wetland
uses them too, and needs no box: farming it only takes the talent or the beast.

A protection never fails: a big hit no monster cast, while the beast or the talent is there, changes nothing.
With nothing protecting you (the beast gone or the talent turned off), it uses the hearthstone at once
(with the stones box ticked), or else gets on a beast and walks out - as soon as one will go on, if not at first. A beast lost on the way out, on a crossing or on a farm's trip to town counts
too. If it cannot get out, the run stops and leaves the character to you. A death there always comes back in
the city, then through the door.

The same applies when a run starts on Polson Wetland with no beast on. Stop moves nothing and tells you
how many minutes the beast will still last; Pause says it too, and a player's `pause`, `stop` or `come`
by message gets it in the answer. While following or coming to a player, the bot never goes to them in
Polson Wetland without the talent: it waits at a door it reaches without going in (from Marion Sea,
the sailing port's). With nothing running, a player's `home` does the same when the farm it goes back to
began on Polson Wetland and you have no talent: it stops at that door and tells them why. (Sent during a
run without the talent, `home` ends it where that is safe, as said above for a run's end place.) A way that
only crosses it (to the water cave, or between the sailing port and
Fertile Wilds) is crossed on a beast, as any trip is. If a teleport or a summons lands it there, it walks
out on the beast to a door and waits there; the hearthstone is used first only with no beast on (and the
stones box ticked). Walk-offs
from a boss go only to Fertile Wilds from there, and never into it. The map survey leaves it out.

### Lava

The volcanic caves' lava lake and magma can be walked on, but a character standing in them loses
HP. The bot treats them as walls (see the lava lake below): it walks, stands and fights only on the
islands and bridges. A monster out in the lava is fought from the shore when it is within your attack's
reach, and left alone when it isn't. On the two maps where lava is the only way between parts of the map
(Deep underground and Demon Castle), it stays walkable. The lava lake of the volcanic cave is also one of
the [danger zones](#danger-zones): with a fusion beast it can be farmed inside, or walked into with
**Walk to**.

### Danger zones

Three places cost a character 45 % of its maximum HP at every pulse, and the pulses can come in
bursts, so leaving fast does not save one that is not protected: the Poison Swamp of Margit
Rainforest, the lava lake of the volcanic cave and the bonfire in the courtyard of Black Forest. The
bot treats them (and one cell round the swamp and the bonfire) as walls: it plans no step in them,
whether it patrols, travels between ports or walks to a spot (unless you are protected and it farms
inside one, or **Walk to** goes to a cell in one). The ready patrol loops of these
maps are moved onto the open ground. If a zone could not be closed without cutting the map apart,
it is left walkable. If a game update moves one of these zones, the bot says that the
danger zone data doesn't match the map and ignores that zone.

The game can still put a character in one of them: a run started there, a teleport, a monster that
pulls it in, a step by hand while the run is paused. The bot then says so and walks it out by the
shortest way, and with the hearthstone when walking doesn't get it out. If neither does, it says so
at once, ends the run and leaves the character to you, never walking it again; a character chain
stops and says why. It doesn't fight with it any more either (at most it drinks potions and heals
while the run ends), and its fusion beast stays on. A big hit that no monster cast, right next to the
swamp or the bonfire, makes it move further off.

The hearthstone is the bot's own way out here, so it follows **Use teleport stones and the hearthstone
from the bag in routes and when stuck** (Advanced, Travel; unticked until you tick it): unticked, the bot
never uses a stone to get out of a zone or off Polson Wetland, not even with nothing protecting you - it
only walks, says that the hearthstone was not used, and if it cannot get out leaves the character to you.
Tick the box if you would rather spend the stone than risk the character.

A window the game opens (a team invite, a notice) takes the walking keys. With **Close windows the
game opens by itself** unticked, one that comes up while the character walks out of a zone doesn't
keep it there: the hearthstone takes it home past the window, which stays for you. With no
hearthstone to use past it (or the stones box unticked), the bot closes that window all the same, and
says so.

Nothing walks into a zone either: on those maps a melee character presses its attacks from where it
stands once in reach (it walks up on safe ground first), no leap or charge lands next to one and no
Escape jumps back into one, a monster standing deep in one is left alone even while it attacks,
following a player who stands in one waits at its edge without teleporting there, and `come`
answers from the edge. Shots still pass over the swamp and the bonfire.

Walking out only limits the damage: a burst can still kill. After a death in one of them the
character never comes back on the spot: with Resurrection Crystals ticked it comes back at the start
of the map with a crystal, otherwise where it would have before (a follower: on the map, unless the
player it follows says otherwise). If you press Stop while the character is inside, the bot moves
nothing and only tells you where it is, and how many minutes its fusion beast still lasts: leave the
zone yourself. Pause, and a player's `pause`, `stop` or `come` by message, say the minutes too.

#### Farming inside a zone

A character can farm inside these zones while it is farming their map, but only when this is turned on
(**Farm inside poison, lava and fire zones when protected**, under **Danger zones and Polson Wetland** on
Advanced's **Fighting** tab; off by default) and only when something protects it:

- in the Poison Swamp, the Poison Immunity talent; or
- in all three, the beast chosen in **Fight as fusion beast** (on the character window's **Fighting** tab),
  when it is a usable Fierce beast ("auto" takes your strongest one; the game's agent must be recent enough
  to read the fusion power). A Swift beast protects too, but your skills are off on it, so it is never used
  to farm.

The two fusion power lines under the box also serve [Polson Wetland](#polson-wetland-and-its-poison), box
ticked or not. **Leave a zone when fusion power drops to (under 10, at your own risk):** goes from 6 to 90
(10 by default), and **Go back into a zone when fusion power is back to:** from 20 to 100 (100 by default).
The go back line must be at least 10 above the leave line: when it isn't, OK raises it and a message says so.
Under 10 is at your own risk: the beast comes off by itself at 0 and can't be put on again under 10, and a
long way out, or finishing a fight first, may use up what is left.

With the talent, the bot goes in once HP is at 95 % and nothing has taken any for 20 seconds, and farms
the swamp like any other ground (it says so once you stand in it); if the talent is turned off meanwhile,
it walks out. Turn the talent on while it farms the swamp on a beast and it goes on with the talent: the
fusion power no longer matters.

With a beast it goes by visits. When a monster is in the zone, the bot waits until the fusion power is back to
the go back line, the beast off meanwhile (taken off after 15 seconds even while monsters strike). Then it
waits for a quiet moment, a little away from the zone,
taking on no new monster for up to 90 seconds. It puts the beast on outside, drinks red potions up to 95 % HP
(the beast raises your maximum HP, not your HP; without a red potion, being at full HP before the beast went on
is enough) and goes in. The beast is kept off only while its power refills and, for 90 seconds at most, while
waiting for that quiet moment: if none comes by then, no monster is left there, or your HP can't be brought up,
the bot farms on with the beast and tries again later. A beast on cooldown is waited for, "auto" passes over a
beast the game refused lately while another Fierce one would do, and a beast that expires within 3 minutes is
not taken in.

Inside, the bot reads the fusion power and the beast every few seconds and walks out, beast still on:

- when the power reaches the leave line (a fight under way ends first while the power allows);
- when the beast is gone or about to expire;
- when HP is under 60 % (at once, even while a fight is being finished), or no monster has been in the zone
  for 45 seconds;
- before a trip to town, a `wait` by message, or the end of the farm.

A protection never fails: a big hit no monster cast, while the beast or the talent is there, changes nothing.

On the way out, only a monster that blocks the way is fought, and only while the beast or the talent
still protects you. The beast comes off outside. After low power it stays off until the power is back, and meanwhile no beast
that costs fusion power is used (a free Swift still may); the farm goes on outside. A treasure chest in
the zone is opened like any other while you farm there. A reason to leave comes first: no chest is started
then, and a walk to one stops; it is tried again later. The protection is what keeps the character alive: a
burst of pulses on an unprotected one can kill before it gets out.

## Several games at once

Have more than one Mist World character? You can run Uncle Farmer for several game windows at the same time.

You only need one copy of Uncle Farmer. It can manage multiple game windows, with a separate bot run for each character.

### Opening another game window

Uncle Farmer itself runs only once per Windows session. If you try to start it again, Windows brings the already-open Uncle Farmer window to the front instead of opening another copy. If that window can't be brought forward, a message says that Uncle Farmer is already open and where to find it (Alt+Tab or the taskbar).

If Uncle Farmer can't start, a message says so and names the log (`logs\bootup.log`) to read.

To open another Mist World window, use **Game → Open another game window** or press **Ctrl+O**. You can also start Mist World again normally.

The agent supports multiple game windows. Each one needs approximately 1 GB of memory, so keep that in mind if your computer has limited RAM.

Each game window is named after its character, making it easier to tell them apart.

### Starting and controlling each character

Once your game windows are open:

1. Select a character's game in the **Games** list.
2. Choose the plan you want that character to follow. Choosing a game selects the plan its character ran last, and so does a different character coming into that game (Switch account); a first character logging in after the login screen leaves your choice as it is.
3. Press **Start**.
4. Select another game window and repeat the process for the next character.

Each game window has its own bot run and operates independently.

For example, you can have one character farming while another is paused. Pressing **Pause** while working with one game affects only that game's bot. The other characters continue their runs without interruption.

The same applies when starting or pausing individual characters: you control each bot run separately through its corresponding game window.

### Stopping all bots

If you want to stop every bot at once, use **Run → Stop every bot** or press **Ctrl+Shift+S**.

This stops all active bot runs across your open game windows.

**A note about files**

While Uncle Farmer is running, it keeps its settings, plans, profiles, scripts, message files, and results open.

Windows may prevent you from moving or deleting these files while the program is using them. Close Uncle Farmer first if you need to manage or clean up those files manually.


## Schedules

Want Uncle Farmer to start farming without having to press **Start** yourself? You can use schedules to run a plan or script automatically at a time you choose.

Open **Run → Schedules** or press **Ctrl+Shift+H**.

The Scheduler has three tabs: **Plans and scripts**, **Tools**, and **Triggers**. Tools schedules
run executable tools independently, using that character's saved tool configuration. Triggers
schedules run the character's current Before or After sequence, preserving its order, delays
and each action's **Must succeed** setting. An empty enabled sequence is reported as an error.
Tools and trigger sequences can run independently of farming's daily-stop window and do not
recursively run Before/After automation. They do not replace the character's last selected
farming plan. Tools that only open configuration windows, such as Sound Silencer, are not
scheduled executable jobs. All tabs share the existing once/daily/weekday timing, history,
busy-game protection and missed-occurrence rules below.

### Setting up a schedule

You can schedule a task to run:

- **Once:** On a specific date and time.
- **Every day:** At the same time each day.
- **Selected weekdays:** On the days of the week you choose.

The schedule list shows when each task is due to run next and whether it is currently enabled.

The **Add** button creates a new schedule. The other options are in the selected schedule's menu (**Applications** key, **Shift+F10**, or right-click). You can also press **Enter** to edit a schedule, **Delete** to delete it (it asks first), Ctrl+Space to turn it on or off and Ctrl+N to add one.

- **Add:** Create a new schedule.
- **Edit:** Change the selected schedule.
- **Turn on or off:** Enable or disable a schedule.
- **Skip this time:** Also a button. Only while a time of the schedule is waiting to start ("now (waiting to start)"): that one time is skipped and the History says you skipped it; the next times run as before. A "once" schedule turns off. A game Uncle Farmer opened for it stays open.
- **Delete:** Remove a schedule.
- **History:** See what happened during previous scheduled runs.

**Edit** never swaps the plan or the character for another one. If the plan or script has since been deleted, it stays in the **Action** list marked "(no longer exists)"; a character that isn't known any more stays in the **Character** list as it was saved. Choose another one to change it.

**When a plan or script is deleted** that a schedule names, the schedule is turned off instead of failing every night: its **Next** column says "disabled: plan ... was deleted", its history says "disabled", and **Edit** opens with a line saying why it is off. Pick a plan or script that is there in **Action** and **Turned on** is ticked for you (you can untick it); changing only the time keeps it disabled. Making the plan or script again with the same name turns the schedule back on by itself, counting from that moment. See **Run → Disabled items**. A schedule written by an older version with a plain character name gets the known character of that name; if two characters share the name, the plain name stays as it is.

Your schedules are saved in `schedules.json`, beside Uncle Farmer's settings. They are preserved when you update Uncle Farmer. Entries this version can't use (written by a newer version, say) stay in the file when it is saved: they are never run or shown, and never lost. The same goes for the character chain (`chain.json`) and the Arnebia transfer's settings and state: the keys of a row that this version doesn't know stay on the row, and so do the counts it can't read and the action in hand of a kind it doesn't have. The lists of piece numbers the transfer keeps (the pieces bought, stored or taken) are this version's own: they are written from what it understands.

### What happens when a scheduled task starts?

A scheduled plan starts just as it would if you pressed the **Start** button yourself.

It uses the character's open game window and follows the same settings, including its plan, log, results, farming day, and ending location.

If the server doesn't answer, the run waits for it, for up to 6 hours as a run in progress does, and says so; **Stop** cancels the wait, and it ends with the day's farming. Once in, the History says how long it waited. If logging the character in fails for another reason, the run tries again 1, 3 and 5 minutes later, and **Stop** cancels it. It isn't tried again when no other try can work, such as a saved password the server refuses or a character with no saved account. If the character never gets in, the History says **error**, with the reason.

Each scheduled occurrence runs only once. If Uncle Farmer is closed or the schedule is turned off when its scheduled time arrives, that run is missed. It won't automatically try again later.

You can check the History to see when a scheduled run was missed.

### What if the game is busy or closed?

Uncle Farmer allows only one bot run at a time for each game window.

If the character's game is already busy with another run, or its game window isn't open, the schedule waits for up to 15 minutes.

It also waits when another character of the same account is on the same server in one of your games: the game lets an account in only once on each server, so logging the scheduled character in would put the other one out. Uncle Farmer says who is using the account.

With two or more games at the login screen, Uncle Farmer doesn't pick one: it waits, and says to close the extras. Tick **Several games at the login screen: use Uncle Farmer's own** in **Run → Schedules** (off by default) and a start nobody pressed (a schedule, a run carried on, a script waiting for its game) takes a game Uncle Farmer opened for a login, or opens one. A game you opened yourself, also with **Open another game window**, is never taken that way, since you may be typing in it. With a single game at the login screen nothing changes.

If the game is still unavailable after that time, the scheduled run is skipped. The History records the reason.

A scheduled task will never stop an existing run just to make room for itself.

### Checking schedule history

The **History** section keeps a record of scheduled tasks, including:

- When each run was supposed to start.
- When it actually started, if it did.
- How it ended: finished, stopped, or encountered an error.
- The reason for a missed or skipped run.
- A summary line from the run's results.

This makes it easier to check whether your schedules are working as expected.


## Results

Curious about how your character did during the last farming run? The Results window gives you a closer look at everything Uncle Farmer has been keeping track of.

You can check your farming time, monsters defeated, items collected, earnings, expenses, and even combat statistics. It's a handy way to see how your character is progressing and where your resources are going.

Open **Run → Results** or press **Ctrl+R**.

### What does Uncle Farmer record?

Results are saved separately for each character. You can review:

- **Time and kills:** How long your character farmed and how many monsters were killed.
- **Contribution:** Your character's contribution.
- **Experience:** Experience gained and levels reached.
- **Arnebia:** Arnebia collected and earned from selling items.
- **Shards:** Every shard picked up, its estimated Shard Broker value, and how many were thrown away, sold, or stored. What the **After farming** list sells or stores of them is counted here too, once the list runs, and so is what a script sells or stores in its `on_stop` block, where Run, Autopilot's script of the day has those steps (never more than was picked up; the arnebia is counted once).
- **Other items:** Items collected during farming.
- **Purchases and withdrawals:** Items bought from shops or taken from the storehouse.
- **Potions used:** The supplies consumed during the run.
- **Skills used:** Every skill your character cast, how many times, how much damage it did and its share of all your skills' damage, its critical hits and misses, and how much it healed. The skills that did the most damage come first.
- **Healing:** At the end, for classes that heal (such as Priests and Sorcerers): how much your own healing skills healed your character, your pet, and anyone else. Potions are not counted here.

- **Danger zones:** when the character farmed inside a danger zone or Polson Wetland: how many visits, the time inside and, when some did, how many ended for low fusion power.

Skills and healing are counted from this version on. Older runs show that they weren't counted.

You can choose which period to review:

- Current run (or the last one).
- Today.
- Yesterday.
- A day of my choice: pick any day with runs from the **Day** list, which shows each date, its weekday and how many days ago it was.
- Last 7 days.
- Last 30 days.
- All time.

Today, yesterday and the days of the **Day** list are the game's days: from 00:00 GMT to 00:00 GMT, when the drop time starts again (05:00 in Pakistan). A night farmed across your computer's midnight counts as one day. A run belongs to the day it started on. The `today` private message command counts the same way.



### Understanding your farming time

The Results window shows two important time values.

**Time used**

This is the total time your character has spent actively farming, displayed in hours and minutes.

Time is not added while the bot is paused or performing a separate job instead of farming. For example:

- Time spent fighting monsters counts.
- Time spent paused does not count.
- Time spent performing a separate task, such as selling shards or cleaning the bag during a run, does not count.

This means the time used can be shorter than the actual time between starting and finishing a run.

**Time remaining**

This shows how much time is left before the run reaches its earliest applicable stopping limit.

Uncle Farmer checks three possible limits:

- **Plan's time limit:** The maximum duration you set for the plan, counted from when the run starts.
- **Plan's scheduled stop time:** The clock time you selected for the plan to stop. For example, if you set it to stop at 10:00 PM, Uncle Farmer stops when that time arrives.
- **Daily stop time:** The daily stopping time configured for your character. It prevents farming from continuing beyond your chosen daily limit.

Whichever limit is reached first determines when the run should end.

**How pauses affect the timers**

Pausing does not stop the stopping limits from counting down. Both the plan's time limit and clock-based limits continue to run, even though paused time is not included in **Time used**.

If no stopping limit is set, Uncle Farmer tells you. Once a run finishes, the remaining time shows `00:00`.

Both time values update while the Results window is open.

### Why a run stopped

Once a run is over, its report has a line **Stopped:** with the reason, in the words that were said at the time: the plan's end, Stop, no potions left, a lost game and so on. Past runs keep it. A run still going has none, and neither do several runs added up, such as a day or a week, nor runs saved by an older version.

### Understanding your earnings

The Results window separates your farming income from the cost of supplies.

- **Earnings so far:** Arnebia collected from monsters or earned by selling items. This also includes earnings from Sell shards and Clean bag jobs performed during the run.
- **Total expenses:** What the bot bought at the shops (a grocer, a potion seller) during the run, at the shops' fixed prices. Supplies the run bought by itself just before or after farming count too; a Restocking supplies you start from the Tools menu doesn't.
- **Net earnings:** Your earnings minus your expenses.

Items your character uses, or takes out of the storehouse, cost nothing here: they may have been made, received as a gift, won in an event or exchanged for gang points. Results lists how many were used, without a price.

**Arnebia paid out while farming** is everything that left the bag on the farm, travel fares included. Fares are not part of the expenses.

Results saved by earlier versions are shown the same way, from the purchases they recorded.

Older results saved by previous versions of Uncle Farmer recorded only the bag's net change in Arnebia. Earnings for those runs are calculated from that saved amount.

### Reviewing other jobs

Results can also show the work done by other tools.

Use **Show** to switch between:

- Farming.
- Gem Maker.
- Equipment Enhancer.
- Daily chores.

For these jobs, you can see what was made, what was used, and how your arnebia changed.

These activities are kept separate from ordinary farming because, for example, shards turned into gems are not loot collected from monsters.

Jobs are also recorded separately when they run as part of a farming session. Daily chores are recorded before farming, while the `gem_maker` script command has its own results.

While a run is paused, nothing is counted as bot activity. Monsters you kill or items you collect manually during that time are not included in the bot's results.

### Reviewing combat statistics

Uncle Farmer also records combat information reported by the game.

Depending on what the game provides, you can review:

- Damage dealt and damage received.
- Hits and misses.
- Critical hits.
- Defence breaks, including the best and most recent.
- Your best normal hit.
- The last monster killed.
- The monsters that dealt the most damage to you.

These statistics require agent version 28 or newer, the same version requirement used for crit-timed combos.

If the game does not provide a particular statistic, Uncle Farmer displays `null` for that value.

### Map by map

When a run farmed two maps or more, its results add a **Map by map** part: for each map, the time spent farming on it (not the trips away from it, nor a pause), its kills and kills an hour, the arnebia and the shards gained on it, the chests opened there and the deaths. A day's or a week's results add the maps up the same way. What was made on a map before the character leaves it (a trip to town, the end of a wait on another map) is counted for that map, and so is a death that sent the character to town. A run that farmed one map shows the results it always did. The Results window's "Last run" shows a run carried on after an interruption whole, its parts added up, as the end of the run does.

### Danger zones in the results

When a run farmed inside a [danger zone](#danger-zones) or Polson Wetland, its results add a line such as "Danger zones: 3 entries, 00:12 inside, left once for low fusion power", and the spoken summary says "zones: 3 entries, 12 min inside, left once for low fusion power". An entry is each time the bot starts farming inside: once the beast is on and it has gone in or, with Poison Immunity, once the character first stands in the swamp. The number of visits that ended for low fusion power is said only when some did. The time inside runs until the visit ends, without pauses, jobs or trips; the walk out of Polson Wetland counts, in the farming time too. Each visit ends once: for low fusion power (the leave line, or a trip the power would not cover), or for anything else (low HP, no monster left, the beast or the talent gone, a trip to town, the end of the farm, a death). If you press Stop while the character is inside, no leaving is counted, since it stays there. A day's or a week's results add these up; results saved by earlier versions have none.

### Quick results and spoken summaries

You don't always need to open the Results window to check how things are going.

- Press **Shift+Pause** to hear a one-line summary of the game currently in front. You can do this from anywhere.
- Press **Ctrl+Shift+R** in Uncle Farmer to hear the same summary for the selected game.
- When a run ends, Uncle Farmer speaks a short summary automatically.

The summary starts with how long the character has farmed and how much of today's public area drop time is left, then the kills, the chests opened and the danger zone visits (when there were any), contribution, experience and any level ups. For example: "farmed 2 h 15 min, drop time left 3 h 20 min, 340 kills, 4,183 contribution, 12,000 experience". The drop time comes from the character sheet; it is left out until the game has shown it. Damage and loot are in the Results window.

You can also change the spoken results settings to hear an update every few minutes or turn these announcements off.

All results are saved in the `results` folder, with a separate file for each character.

While a run is going, Uncle Farmer also keeps what it has earned so far in a small file in that folder, ending in `.running`, and renews it every couple of minutes. If the program or the computer stops before the run ends, the next start adds those results to the character's results and removes the file, so a power cut loses at most the last couple of minutes.

## Keyboard shortcuts

Every command of the menus can have its own keys, and each key works **only in Uncle Farmer**, **in
Uncle Farmer and in the games only**, or **everywhere, even in the game** (and in any other program).
Out of the box the keys are the ones listed in **Help, Keyboard shortcuts**: Pause and Shift+Pause
work everywhere, the others only in Uncle Farmer.

**In Uncle Farmer and in the games only** works in the bot's windows and in the windows of the games
in its Games list, and nowhere else: in your browser or any other program the key does what it
always did. In a game, the key no longer reaches the game, as with a key that works everywhere.

Change them in **File, Keyboard shortcuts**. The list holds every action, with its keys and where
they work. Select one, type its keys in **Keys** (for example `Ctrl+Shift+R`, `F7` or `Shift+Pause`;
leave it empty for no key) and choose where they work in **Works**. Or press **Press the keys...** and
press them: a small window takes the next keys you press (with Ctrl, Alt or Shift), and Escape leaves it
without changing anything. NVDA's own keys never reach it. The keys are typed as text, so
NVDA's own keys never get in the way. The **Note** below says what to know: keys the bot can't use,
another action that has them already, or what a key that works everywhere takes away. **Default for
this one** and **All the defaults** put the bot's keys back. Nothing is kept until **Save**, and the
new keys work at once.

The same settings are in `shortcuts.txt`, beside `settings.json` in the Uncle Farmer folder, one line
an action, for players who prefer a file:

    run_toggle = Pause = global
    game_mute = Ctrl+M = inapp
    game_next = F11 = games
    game_show = none = global

`global` works everywhere, `games` in Uncle Farmer and in the games only, `inapp` only in Uncle
Farmer, and `none` means no key. **Open the file**
opens it in your editor; after editing it, **Read the file again** brings it into the window (or
restart Uncle Farmer). A line that can't be used is said in the Log tab when Uncle Farmer starts, and
that action keeps its default. Your own comments (lines starting with `#`), blank lines and any line that
can't be used stay in the file when it is saved from the window, so a line written by a newer version is
never lost; they are said again at every start until you correct or remove them. Saving changes the
line of an action you changed (the old text of a line that couldn't be used is kept above it as a comment)
and adds the lines of the actions the file doesn't name yet at the end. An action named twice takes its
last line, so when you save, a line of an action that has another line further down is turned into a
comment: it is no longer said at every start. A line that can't be used and has no better line after it
(a key the bot doesn't take, a mistake) stays as it is, because a newer version may be able to read it: to
clear it, correct it or remove it in the file (**Open the file**), or choose a different key for that action
in the window and save, which keeps the old line above the new one as a comment.

A few rules keep the keys usable:

- A letter, a digit, Space, an arrow, Insert, Delete, Home, End, PageUp or PageDown needs Ctrl (they
  would be typed into the bot's own boxes otherwise). F1 to F24 and Pause can be used alone.
- Ctrl+Alt with a letter is refused: on many keyboards it is AltGr, which types characters.
- Ctrl+C, Ctrl+V, Ctrl+X, Ctrl+A, Ctrl+Z, Ctrl+Y, Ctrl+Insert, Ctrl+Tab, Ctrl+PageUp, Ctrl+PageDown, F10,
  Shift+F10, Alt+F4 and Ctrl+F4 are kept
  for every window.
- Two actions can't share a key.

**A key that works everywhere is taken away from every other program** while Uncle Farmer runs: the
game, NVDA, your browser. Ctrl+M from everywhere means the game never gets Ctrl+M. Choose keys no
program uses, such as Pause or a key from F7 to F12 with Ctrl or Shift. When another program holds a
key already, Windows refuses it: the Log tab says so, and the key then works in Uncle Farmer only.

A key that works everywhere acts on the game in front when that is one of yours: the Games list
selects it first, so the next key goes on with the same game. From any other program it acts on the
game selected in the list. A command that opens a window, such as Bag and supplies, brings Uncle
Farmer to the front first; while a window of Uncle Farmer is already open, it waits ("Close the open
Uncle Farmer window first").

These commands of the **Game** menu are made for keys that work everywhere, and have no key until you
give them one:

- **Select the next game** and **Select the previous game**: the next game in the list (round the
  end), said with its character, map and what its bot does.
- **Speak the selected game's status**: the same, then what its bot is doing and its HP.
- **Bring the selected game to the front**: its window, out of the taskbar if needed.
- **Force-close this game**: ends the game's program, after a question that is answered No unless you
  choose Yes (see "Bot tab"). It has no key until you give it one, and the Keyboard shortcuts window says
  what such a key does. A key that works in the games closes the game in front when it is one of yours
  (after the question), so it is best left without one, or on a key you will not press by accident.

The keys of the lists and editors (Delete in the Games list, Enter on a plan, F5 and Ctrl+S in the
script editor...) stay as they are.


## The game's own voice

When Uncle Farmer is running, it can mute the game's speech so you can use your computer without hearing the game speak over other applications. Game sounds and music can still play.

The game can speak in different ways:

- **Screen reader:** The game sends text to its screen reader output, which is normally read by NVDA when NVDA is selected as the game's default speech system. Muting the game's speech stops this game output; it does not turn off NVDA or stop it from reading other applications.
- **SAPI:** Uses Windows Speech API voices to speak the game's messages. These are Windows text-to-speech voices.
- **Own voices:** Uses the voices built into Mist World instead of relying on a screen reader or Windows SAPI.

The **combat announcer** is another source of spoken information. It announces combat details, such as damage numbers. Uncle Farmer mutes these announcements along with the rest of the game's speech.

**Let NVDA finish what it is reading**

Before a line of its own, the game tells NVDA to stop talking, which cuts off whatever NVDA is
reading to you, even in another program. Tick **The game speaks without cutting off NVDA** (File,
Settings, Speech and language; off by default) to hold that back in every game: the game's lines
then wait their turn after what NVDA is reading. When the game talks a lot, in a fight for
instance, they can queue up and come late; press Control to stop NVDA, as usual. A muted game says
nothing and cuts off nothing, whatever the box says. A game started before this version needs a
restart, and Uncle Farmer says so once. SAPI and the game's own voices don't use NVDA and are not
changed.

**Choose when to mute the game**

You can configure when Uncle Farmer mutes the game's speech, in **File, Settings, Speech and
language**:

- **While a bot runs:** Mutes the game only while your character is farming.
- **Always:** Keeps the game's speech muted whenever Uncle Farmer is running.
- **Never:** Leaves the game's speech alone.
- **Whenever its window isn't in front:** Each game talks only while its window is in front. Switch
  to a game and it talks; switch to another game, to Uncle Farmer or to any other program, and it goes
  quiet. Made for playing with several games open: only the one you are in speaks. A bot running in a
  game doesn't change it.

Each character can have its own choice, which wins over that one: **Character settings, Overview,
Mute this character's game's own speech** (the same choices, and **As File, Settings, Speech and
language says**, the default). For example, one game always quiet while the others follow the window
in front.

With **Whenever its window isn't in front**, Ctrl+M and Ctrl+U still work, until you next switch
windows. A game the bot silenced that way talks again when you choose another mode for it, and when
Uncle Farmer closes. Pausing a bot leaves such a game to the window in front too: a game that is
behind another window stays quiet, and the one you switch to keeps talking, after the pause as before it.

A game that doesn't take the command (it is still starting, or its sound isn't loaded yet) is asked
again every few seconds, in every mode, until it does. Ctrl+M and Ctrl+U say "The game's sound isn't
ready yet" for such a game, and a bot that starts in it says that it couldn't turn the game's speech off.

A game muted by **Always** talks again when you choose another mode for it (while a bot still runs
in it, **While a bot runs** keeps it quiet until the run ends), and **Always** mutes it again when you
come back to it. A game you muted or unmuted yourself, with **Ctrl+M** or **Ctrl+U** or by sending it
`mute` or `unmute`, stays as you left it.

If Uncle Farmer stopped without giving a game its speech back (a crash, or closing it by force while
a bot ran), that game stays mute. The next time Uncle Farmer starts, it finds the game silent and
lets it talk again, unless its mode keeps it quiet (**Always**, or **Whenever its window isn't in
front**, which decide for themselves) or you muted it with **Ctrl+M** since.

**Mute or unmute a game manually**

You can also control speech for individual games:

- Press **Ctrl+M** to mute the selected game in the Games list.
- Press **Ctrl+U** to unmute it.
- Open the **Game** menu to mute or unmute every game at once.

If you manually mute a game, Uncle Farmer keeps it muted even after the farming run ends.


## Quick phrases and teammates

Quick phrases let you send frequently used messages without typing them every time. You can assign phrases to keyboard shortcuts and set them up separately for each character.

**Using quick phrases**

- Press **Shift+1** through **Shift+=** to send the phrase assigned to that shortcut.
- Press **Shift+Backspace** to configure your quick phrases.
- Each character has their own set of phrases.

Some phrases do more than send chat messages. Phrases beginning with certain control codes perform actions in the game instead. These controls are described in the game's help under **Quick Phrase Controls**.

**Quick phrase controls for teammates**

These special codes help your character find or coordinate with teammates:

- `/6` — Target the next teammate shown on the map.
- `/5` — Target whoever is attacking you.
- `/4` — Target whoever is attacking your current target.
- `/3` — Target whoever your current target is attacking.
- `/7` — Target the weakest teammate within 20 yards.
- `/8` — Target the weakest teammate within 30 yards.
- `/0`, `/1`, and `/2` — Set or cancel the team's navigation target.

At the beginning of a run, Uncle Farmer lists what each quick phrase does in the log. It does not display the actual phrase text there. You can also check the phrases under **Character → Scan**.

Uncle Farmer can add some missing control phrases automatically for certain character classes. For example, a Priest, Sorceress, or Witcher may need `/6`, `/5`, `/4`, or `/7`.

These phrases are added only to empty quick phrase slots. Existing phrases are never overwritten. This behavior is controlled by the `fill_empty_phrases` profile setting.

If you change this setting or update the phrases, restart the game so it can load the new agent.

**Finding and reaching teammates**

Uncle Farmer can also help your character locate teammates:

- It uses `/6` to get the map position of a teammate who is not currently visible.
- If your character is more than 20 yards away from the team leader and on the same map, Uncle Farmer can press **Shift+P** to teleport to the leader. It checks approximately every 50 seconds.

The `come` and `follow` commands can use these features when the target is leading the team.

**Leading a team (the Team tab)**

Character settings has a **Team** tab. Nothing on it does anything until you tick it, and each
character keeps its own choices.

- **Accept requests to join my team.** When a player asks to join, the game plays a sound for the
  leader. Uncle Farmer hears it between fights and lets in only the players you allow, chosen in
  **Who may join**: your trusted players (Private messages), your friends in the game, or the
  names and ids you type (a name or id followed by `@` and a server, such as `Kim@S1`, counts on that
  server only, as in Private messages). Anyone else is left waiting: the bot never presses "refuse", and the log
  names them once. Requests that arrived while the bot wasn't farming are looked at as farming
  starts.
- **Remove members who go offline.** Every few minutes (or only when the run passes through a
  town), the bot opens the member list and presses the game's info key (G) on each member. The
  game answers for a member who is online and says nothing for one who isn't. A member who doesn't
  answer is asked again, with twice the wait, before being removed.
- **Hand the team over when the run ends**, to the first player of your list who is in the team (the
  list can hold `Kim@S1` too: that player on that server only).
  A run here means a plan or a script that farms: a tool from the Tools menu, Dungeons included,
  neither hands the team over nor stays in town.
  If none of them is, the team stays with your character and the log says so.
- **Create my team when the run starts**, with the name you type (letters and numbers), wherever
  the run starts. If your team has another name, the bot can disband it and make it again (a
  separate tick, as disbanding sends everyone out of the team).
- **Leave a team another player leads** when the run starts.
- **After the run, stay in town and manage the team** until you stop the run. A script can do the
  same with `manage_team`, which first sets the team up as a run's start does (leaving another
  player's team, making yours). If both are ticked, the team is handed over and the bot doesn't stay;
  it stays only when nobody from the list is in the team.

If another player disbands the team or becomes its leader, Uncle Farmer stops managing it for the
rest of the run and says so. Healing teammates while following is on the same tab. Its **Team
Monster Hunting** group works only while a plan or script farms outside a dungeon: never while the
character follows a player, and never in a dungeon (the group's **When it is used** box says so).


## Chat

Uncle Farmer has a built-in chat window that lets you read and send game messages while your character is farming. Open it with **Messages → Chat** or press **Ctrl+T**.

Messages are sent through the game itself, so you can chat while the bot is running without interfering with its controls.

The Chat window has two tabs. Press **Ctrl+Tab** to switch between them.

### Channels

The Channels tab lets you read and send messages in the game's chat channels.

You can choose from:

- All
- Team
- Gang
- Nearby
- Map
- Global
- International
- Private channel
- Notices, which includes loot and event announcements

Press **Ctrl+1** through **Ctrl+9** to jump directly to a channel. Each channel also shows its unread message count.

Messages appear with the newest ones at the bottom.

To send a message, type it into the message field and press **Enter**. The field's label shows which channel will receive your message.

When **All** is selected, your message is sent to the same channel as the currently selected message.

**Several international rooms and private channels**

The game lets you be in more than one international room (French and English, for example) and
more than one private channel at once. Each of them gets its own line in the channel list, where
International and Private channel were, such as **International: French** or **Private channel:
room 136**; there is no line mixing all the rooms. A room shows up once the game has shown it (the
room up in the game, or one a message came from) and shows its name once you have switched to it in
the game; until then it shows its number.

A message typed in a room's own line goes into that room, whichever room the game has up. A reply
goes back into the room of the message you reply to. This needs the agent that comes with this
version: restart the game once after updating; with an older agent the channel list is as before.

### Private conversations

The second tab lets you read and send private messages.

It has two lists:

- **People:** Shows players you've chatted with, with the most recent conversations first. Unread message counts are also shown.
- **Messages:** Shows the conversation between you and the selected player, including messages you've typed directly in the game.

**Reply to the last private message.** **Messages → Reply to the last private message**
(**Ctrl+Shift+Y**, also in the Chat window; change it in **File, Keyboard shortcuts**, where it can
be set to work from anywhere) opens the Chat window of the game that received the latest private
message, on the player who sent it, with the cursor in the Message box. What you had already typed
there stays. Messages hidden by your chat filters and games that have closed don't count. If you had
already given Ctrl+Shift+Y to something else, your choice stays and this command has no key until
you give it one.

To send a private message, type it into the message field and press **Enter**.

**Starting a new conversation**

Use the **New chat with** field to enter a player's name or game ID, then press **Enter**.

You can also open its list with **Alt+Down Arrow** and select someone from:
- Players you've chatted with.
- Players currently visible in the game.

A player's name works if the game has shown it since you opened it: they were in sight, said something in a channel you receive, messaged with you, or are in your friends list and you opened that list (offline friends too). A game ID works for any player.

**Names and numbers**

The game sends a private message to an ID, without the name. People shows the name when the game has
shown it since you opened it, or the one you typed to begin. Otherwise it shows the last name Uncle
Farmer saw for that ID on that server, even in an earlier session, and the number when there is none.
The number turns into the name as soon as the game shows it.

The names are kept in `profiles\_player_names.json`, on your PC only: IDs, names and servers, never a
message. They are only shown. A player may have changed name since, so a kept name never decides who a
message goes to or who is trusted. To forget them all, close Uncle Farmer and delete the file.

### Reading and copying a line

In either Messages list, the context menu (the Applications key or Shift+F10) has **Read in a text
box**, which puts the line (where it was said, who said it, the words and the time) in a box you can
go through letter by letter, and **Copy** (**Ctrl+C**), which copies the same to the clipboard.

### Writing privately to someone in the chat

Select a written line and press **Enter**, or choose **Private message to this player** in its menu
(**Shift+F10**). The Private chats tab opens on your conversation with that player, ready to type
into. **Enter** on a voice message still plays it. The game's own lines and what your character said
have no other player to write to. A line heard on the other server, before the game changed account, opens nothing: that name may be another player now.

### Replying to a message

Right-click a message in either chat tab, or select it and press **Shift+F10**, then choose
**Reply**. The message field gets the sender's `@username` prefix automatically. A reply preview
shows the original sender and message. Type your response and press **Send** or **Enter**.

The reply stays addressed to the original channel or private conversation even if new messages
arrive or you select another conversation. Selecting Reply repeatedly does not duplicate the
prefix. **Cancel reply** or **Escape** cancels reply mode and keeps the body of your draft. If
sending fails, the draft and reply target remain available for retry. Messages without a sender,
such as notices, cannot be replied to.

### Chat filters

Right-click a message and choose **Add to filter list** to hide messages with exactly that text.
The rule is saved immediately. Matching uses the message body, without its sender, channel or
displayed timestamp, and applies across all games' Chat windows.

Open **Chat filters** from either chat tab to manage rules:

- **Filter list** shows hidden messages still in the current game's chat buffers and the rules
  responsible for hiding each one. **Restore selected message** disables all rules matching it;
  other messages hidden by those rules also return when you save.
- **Filter settings** lets you add, edit, delete, enable and disable rules. Changes in this
  window apply only when you press **Save**; cancelling leaves the saved rules unchanged.
- **Exact message** matches the complete body. **Contains text** matches a word, phrase or
  sentence anywhere in it. **Wildcard** matches a complete pattern: `*` matches any number of
  characters and `?` matches one character. For example, `*hello*` matches any body containing
  `hello`. Patterns are not regular expressions.
- **Match case** controls whether uppercase and lowercase differ. **Test filter** in the editor
  checks a sample message without changing chat or saving the rule.

Filtering changes only what the Chat message lists show. Delivery, voice messages, speech,
notification tones and automatic private-message handling continue normally. No messages are
deleted by a filter. Rules, including their text or patterns, are saved in application settings
and survive restarts; the chat history itself remains in memory. Old messages that have already
left the existing bounded chat buffers cannot be restored.

### Voice messages

You can record and send voice messages from either tab using the buttons beside **Send**.

When a voice message arrives, it appears as a message marked **voice message**.

- Press **Alt+Y** or **Enter** to play a selected voice message.
- Press **Alt+V** to start recording using the game's microphone.
- Press **Alt+V** again to stop recording and send the message.
- Press **Escape** while recording to discard it.

The game supports voice messages only in Team, Gang, and private conversations. The voice message button indicates when the selected channel does not support them.

A voice message goes where it was going when you started recording, as said then, even if you look at another line or tab before you send it.

**Voice message processing**

Uncle Farmer improves recorded audio before sending it:

- Removes background hum and silence.
- Adjusts the volume to make it more consistent.
- Sends audio at twice the game's usual quality, using the game's own sound format.

Each voice message can be up to 20 seconds long. Longer recordings are divided into smaller messages of similar length. For example, a 45-second recording becomes three 15-second messages, sent one after another.

Recording stops automatically after five minutes.

Voice messages require agent version 42 or newer. Restart the game after updating the agent.

**A game playback issue**

There is a known game issue that can affect voice messages when two game windows are open. One game may play all voice messages too slowly, making the voices sound unusually deep.

Agent version 51 fixes this issue.

If you prefer to keep the game's original deep voice playback, open **File → Settings → Speech and language** and untick **Fix the speed of voice messages the game plays by itself**.

Every open game window plays voice messages as the game normally would. You can turn the setting back on at any time; restarting the game is not required.

### Chat and speech settings

You can choose when Uncle Farmer reads new messages aloud:

- **Only when Chat is open:** Reads messages only while the Chat window is open. This is the default.
- **Always:** Reads new messages even when Chat is closed.
- **Never:** Does not read new messages aloud.

You can also choose which channels are read aloud. Team, Gang, and Nearby are enabled by default.

With more than one game open, every chat line read aloud starts with the name of the character whose game received it. A Team or Gang line that reaches two of your characters is read once for each, with each name.

**Message tones**

You can use different notification tones for trusted players and everyone else. You can also choose not to play a tone.

Private message readouts follow your configured speech settings.

### Message sending limits

**Message timestamps**

You can choose whether to show the time after each message. If timestamps are enabled, you can use either a 24-hour or 12-hour clock.

The game limits how quickly messages can be sent:

- One message line every two seconds.
- Three seconds between messages in Global chat.

These limits apply to all channels and private messages together.

Uncle Farmer manages a message queue for chat messages, automatic replies, and responses to trusted players. It also accounts for messages you type directly in the game.

If the game drops a message because it was sent too quickly, Uncle Farmer tries sending it again. Messages are limited to 200 characters and are split at spaces when necessary.

### When the game window is active

When a game's own window is in the foreground, Uncle Farmer does not read incoming messages aloud or play notification tones. You can still see the messages in the log and Chat window.

### Chat history

Chat messages are not saved to files. Uncle Farmer keeps them in memory only while the application is running. Closing Uncle Farmer clears this chat history.


## Private messages

Uncle Farmer can automatically reply to private messages while your character is farming. You can also mark certain players as trusted so they can send commands to control your bot.

Open **Messages → Private messages** or press **Ctrl+Shift+M**.

### Automatic replies to strangers

When someone who is not on your trusted list sends a private message, Uncle Farmer can reply automatically.

It sends a few replies at a time, choosing from the messages you've configured. It does not repeat the same reply twice in a row.

After sending its replies, Uncle Farmer sends a goodbye message and stops responding to that player for one hour.

The same player never gets two automatic replies within 20 seconds: what they write meanwhile still shows in Chat and in the log, with no reply of its own. Their count of replies starts over once the quiet hour after the goodbye is past, or after a silence longer than it. If you set a reply delay longer than the quiet time, the quiet lasts a little longer than that delay instead, so that two bots can't go on answering each other all night.

You can edit the replies to use your own wording. The default messages are polite responses that let people know you're away. The replies and the goodbyes are kept in two text files, one line each; if you add notes of your own to a file (a blank line, or a line that starts with `#`), they stay in it, where they were, when you save from this window, which lists the replies and the goodbyes only.

**Using a player's name in replies**

You can include `{name}` in a reply. Uncle Farmer replaces it with the sender's name.

There is also a **Call them by their name** option. When enabled, Uncle Farmer adds the sender's name to the beginning of a reply that does not already contain `{name}`.

### Trusted players

You can add trusted players using either their character name or game ID. Both types of entries can be mixed in the same list.

A name can belong to another player on another server. An entry followed by `@` and a server, such as `Kim@S1` or `2001@S2`, is trusted on that server only. The names and IDs you add get the server of the character selected in the Games list. An entry without a server is trusted on every server, so add the server to the ones you listed before.

Trusted players can use commands to check information or control your character. Their messages are handled according to your configured speech settings.

Trusted players do not receive the automatic replies intended for strangers.

**Accept their team invites** is obeyed whether or not a bot is running: unticked, a trusted player's team invite is closed like any other window the game opens.

**When the game window is in front**

When a game's own window is in the foreground, you handle private messages yourself. Uncle Farmer does not read them aloud or play notification tones, but the messages still appear in the log and Chat window.

Uncle Farmer also does not send an automatic away reply while the game window is in front.

Trusted commands can still work in this situation unless **Take their commands while game window is in front** is disabled.

### Commands from trusted players

Trusted players can send commands by private message. The command must be sent as the whole message.

Available commands include:

- `help` — Lists available commands.
- `help follow` — Explains the `follow` command.
- `status` — Checks the bot's current status.
- `where` — Checks your character's location.
- `players` or `who` — Lists nearby players, starting with the nearest.
- `pet` — Reports your pet's HP and MP.
- `leader` — Makes the trusted player the team leader.
- `results` — Gets farming results.
- `today` — Gets today's information.
- `bag` — Checks your character's bag.
- `drop` — Checks drop information.
- `pause` — Pauses the bot.
- `resume` — Resumes the bot.
- `stop` — Stops the current run.
- `start [plan]` — Starts farming, optionally using the named plan. A part of the name is enough when it fits one plan only; when it fits several, the answer lists them and nothing starts.
- `home` — Sends your character home.
- `come` — Sends your character to the trusted player.
- `follow` — Follows the trusted player.
- `unfollow` — Stops following.
- `buff` — Enables buffs while following.
- `add` — Accepts a team application.
- `leave`, `quit`, or `quit team` — Leaves the team.
- `mute` — Mutes the game.
- `unmute` — Unmutes the game.
- `quit game` — Closes the game. In a character chain, the chain stops too.
- `next` — In a character chain: this character counts as done today, and the next one logs in and farms.
- `wait [minutes]` — Logs your character out for a while, then back in, and the run goes on (off unless ticked, see below).

One action at a time: while one is under way (a wait, a walk home, `come`), another action is answered "Busy, one command at a time. Still on: ...". Questions (`status`, `where`, `results`...) and `stop`, `pause`, `resume` and `quit game` are always answered.

Send `help` to see the available commands. You can also send `help` followed by a command name for more information.

Uncle Farmer automatically accepts team invitations from trusted players. It declines invitations from other players by pressing **Escape** while the bot is running.

### Using `wait`

`wait 45` logs your character out for 45 minutes, then logs the same character back in and the run goes on where it was (the minutes logged out don't count in its results). `wait` alone waits the minutes set in **Private messages**. It works only with **They may log me out for a while and back in (wait)** ticked there; otherwise it answers "That command is turned off in Uncle Farmer's Private messages settings."

The bot logs out the way you do (the setting menu, F1, then Switch account) and logs back in with the game's saved account, so the character must have been logged in once with Uncle Farmer open. While logged out, no private message can reach it. Meanwhile the Games list says **Logged out for a while** with the minutes left, and the **Pause** button (F6) reads **Log back in now**: press it to end the wait early. Press **Stop** in Uncle Farmer during the wait and the character stays logged out; a trusted player's `stop` message ends the wait the same way. While the wait lasts, questions such as `status` are still answered, and any other command is answered "Busy". If logging back in fails five times, a minute apart, the run stops.

The game lets an account in only once on each server. So when the wait is over and another character of the account is on that server (in one of your games, this one included, or about to be logged in), your character stays logged out until the account is free: Uncle Farmer says who has it, the Games list says **Logged out: waiting for its account to be free**, and **Log back in now** says why it still waits. It logs back in by itself as soon as the account is free, however long that takes; **Stop** ends the wait, and the character stays logged out. If you log that character back in yourself meanwhile, the bot simply goes on.

It stays logged out in the same way while its game window is used: you play another character there (on whatever account), another account sits there at its characters or in the server's queue, or, for a wait with no run, a run or a character chain is started in it. The Games list then says **... waits for this window to log back in**, and it logs back in once the window is back at the login screen. While you play another character there during a run's wait, before its minutes are over too, the window is yours within a few seconds, as during a pause: the game speaks, and your own Shift, Ctrl and Alt work in it. An account found at its characters once the minutes are over gets it in the same way. **Stop every bot** ends a wait with no run even when a run has started in its window; a **Stop** that comes while the login is under way says that it may still bring the character in.

### Using `come`

The `come` command sends your character to the trusted player.

How it works depends on whether Uncle Farmer knows the player's location:

- If the player is one of your characters running in the same Uncle Farmer session, it can use their exact location.
- Otherwise, it uses the player's last known location from any game, provided that location is no more than 10 minutes old.

For more accurate directions, send `come` together with the player's location. You can copy a location from the game using **E**, followed by **Shift+C**. This includes the map and coordinates.

You can also send `come` followed by a map name.

Your character stops farming, travels to the target, and waits nearby. If it is already following someone, `come` simply helps it close the distance.

### Using `follow`

The `follow` command makes your character stay with a trusted player.

Your character will:

- Move closer when the player gets too far away.
- Fight monsters attacking your character.
- Help fight nearby monsters that the player is fighting.
- Follow the player when they change maps.

For your own characters, Uncle Farmer can follow them anywhere. For other players, it uses the map exits to travel between maps.

Starting `follow` stops the current farming run. If Uncle Farmer cannot find any sign of the target for one minute, it waits where it is and teleports to the team leader (Shift+P) as soon as the game allows; only you stop the follow.

**How it follows** (Character settings, Team, group **Following a leader**):

- **Role while following:** help the fights and heal (the default); **heal only**, never attacking, not even what attacks it, so its heals are never held up by an attack (for a healer with its tank in a dungeon); or **attack only**, never healing the team.
- **Attack the monsters that come near the player before anyone hits them**, within the tiles you choose. Unticked, the character helps only with the fights already going on.
- **Help with the team's fights.** Unticked, it fights only what attacks it (and, with the box above ticked, what comes near the player).
- **Keep this many tiles from the player** (3). A character that heals keeps within its heal's reach minus 1 tile, whatever you set.
- **Never attack these monsters while following**: names, separated by commas - a dungeon's bosses, for instance. Field bosses are already left alone.

A script's `follow` line can set the same choices for one follow: `follow Tank role=heal distance=6 skip="Bone Dragon"` (see the scripting guide).

**Bosses while following.** With **Keep my distance while fighting a boss** ticked (Character settings, Bosses), a character that fights from afar keeps off a boss the team is on, between fights too, and a healer only does the same. A boss the team is on is one that strikes you, or one already hurt that you have seen; a field boss counts whatever **Keep away from bosses** says. The bot doesn't walk up to the player standing beside it: it keeps the steps you chose from the boss (a healer only keeps them all, even beyond its attack's reach, and even with no attack on a skill key), at a spot within its heals' reach of the player where there is one, and as near the player as that lets it otherwise. A character that heals the team also keeps as many teammates in sight within that reach as it can, and the moves it makes during a fight take the same reach into account. Its walks go round the boss, and a walk to where the player is, or was last seen, ends at those steps when that place is beside the boss. A `come` still walks right up to the player. A Priest's **Heal**, which the bot counts as reaching 15 tiles, then can't reach a player fighting right next to the boss at 19 steps: choose fewer steps to keep healing them. Once the player is well away from the boss, the bot follows as usual.

**Buffs while following**

Buffs are disabled by default while following someone. Healing, shields, and dispels can still be used.

- Send `buff` to enable buffs for the rest of the follow session.
- Send `buff off` to disable them again.

Every new follow session starts with buffs disabled.

### Stopping follow

Send `unfollow` to stop following the player.


## Updates

Uncle Farmer can check GitHub for newer versions and help you install them.

When a new version is available, it shows the release notes so you can review what's changed before deciding whether to update.

You can also check manually through **Help → Check for updates**.

### Installing an update

When you accept an update, Uncle Farmer handles the download and installation for you.

The process works as follows:

1. **Check the signature:** Uncle Farmer checks that the new version was signed by its developers. This applies to the builds of the Dev channel, and to stable releases once they are signed too.
2. **Close the games:** If a bot is running, Uncle Farmer asks before stopping it. If any Mist World windows are open, it asks before closing them. This is necessary because the game loads the Uncle Farmer agent when it starts. The agent is a component that allows Uncle Farmer to interact with the game, and it must be replaced along with the application.
3. **Download:** It downloads the new version from GitHub.
4. **Verify:** It checks the downloaded files before installing them. When the version is signed, they must be exactly the signed ones.
5. **Install:** Uncle Farmer installs the downloaded version and restarts itself.
6. **Start playing again:** Once the update is complete, you can open Mist World again. The game will load the updated agent.

The update process does not send your personal or game information to GitHub.

### When an update is refused

When a version must be signed and something is wrong with its signature or its files, Uncle Farmer doesn't install it, and a message says why. The version you have still works, and nothing in it has changed.

- When the files of the signature couldn't be downloaded, try again later.
- When the message speaks of your antivirus, see whether it removed or changed a file, then try again.
- In any other case, wait for the next version, or tell the developers.

A version your copy would refuse is not offered when Uncle Farmer starts. **Help → Check for updates** says why.

**When Windows security blocks an update** (an antivirus, or Windows' Smart App Control, stops one of its files), Uncle Farmer says so in plain words: the update wasn't installed, and the version you have still works. Look at what your antivirus kept back, then try again; the details are in the update log the message names.

You can always [update manually](#updating-manually) instead.

### Update settings

Open **File → Settings → Updater** to manage update options.

Here you can:

- Check your currently installed version.
- See the source of the current version.
- Enable or disable the startup update check.
- Choose a release channel.
- Ask Uncle Farmer to offer a version again if you previously declined it.
- Save your settings and check for updates immediately.

The **Look for a new version when Uncle Farmer starts** option controls whether Uncle Farmer checks GitHub each time it starts.

### Choosing a release channel

Uncle Farmer offers two release channels:

- **Master:** The stable release channel. This is the default and contains the hand-made releases also listed in the README.
- **Dev:** The development channel. It offers builds made from the `dev` branch whenever changes are pushed to GitHub.

Dev builds let you try newer changes sooner, but they may contain bugs or unfinished features.

A development version includes its build number in the version name. For example, `0.9.0-dev.57` means the 57th development build after version `0.9.0`.

Each channel offers only its own releases.

If you switch from Dev back to Master, Uncle Farmer keeps your current development version until a newer stable release is available. To return to the stable version immediately, download the stable release ZIP and unpack it over your existing Uncle Farmer folder.

### What happens to update files?

During an update, Uncle Farmer downloads and unpacks files into an `update` folder beside the application.

After the update succeeds, fails, or is cancelled, Uncle Farmer removes the temporary update files and cleans up that folder.

This cleanup affects only the `update` folder. It does not delete your profiles, plans, settings, or other personal data.

Update activity is recorded in `logs/updater/updater.log`.

### Updating manually

You can also install an update yourself:

1. Close Uncle Farmer and all Mist World game windows.
2. Download the newer `UncleFarmer-<version>.zip` file.
3. Unpack it over your existing Uncle Farmer folder.

Your existing user data is preserved.

After updating, check **What's new.txt** to see what has changed.


## The game in another language

Uncle Farmer works with any of the game's language packs, using `language\lang.txt`, not just English. It reads the same language files as the game and translates what it sees back into English. This helps it recognize the same potions, skills, monsters, pets, and menus regardless of the selected language.

Anything the language pack leaves untranslated is already in English. Player names are never changed.

**Changing the game language**

To use another language:

1. Choose your preferred language in Mist World.
2. Restart the game so the new language settings take effect.

Uncle Farmer will then read the language files for the selected language.


## Contact

Need help, found a bug, or have a suggestion? Uncle Farmer provides a couple of ways to get in touch.

### Contact the developer

Open **Help → Contact the developer** to see the developer's email address.

The window provides buttons to write an email or copy the address so you can contact the developer using your preferred email application.

If you're reporting a bug, opening an issue on GitHub is usually the best way to share the details and help track the problem.

### Prepare a report

**Help → Prepare a report for the developers** puts everything the developers need into one zip
file: choose today, the last 3 days or the last 7 days, then where to save it (the Desktop by
default). It holds those days' logs and field logs, each character's log (only the lines of those days), the start, close and update logs, the menus
seen, the agent's own logs of the games of those days (from `agent\run`), your character profiles,
plans, scripts and settings. Every e-mail address in it is replaced with `<email>` and the Windows
user name in a path with `<user>`, and the agent's port files are never in it. Everything else is
in it as it is: your character names and ids (also in the names of the files `logs\chars` and `profiles`), the names of the players you trust, your saved
replies, the names of players seen in the logs, the folders you set. Read the choices in the dialog
before you send it. Send that one file instead of the two folders.

The field log (`logs\field-<day>.jsonl`) also has a line for every skill cast: when, how many hits
and critical hits, the damage, and the rage or combos before it, so a log tells how a class really
fights. It also has a line for a skill pressed again and again that was never cast (cut by a hit,
refused or the target lost), for a skill page that would not turn, and for every dispel, and every
free cast pressed that way in a fight, whether it went. A skill pressed once (**Press a skill again
and again until the game casts it** unticked) has no line when the game refuses it. It also
has a line for every monster skill that struck you or your pet (which monster, its
skill, how far, the damage), and one for every walk that got stuck, with the last monster skill
that struck you and how long before. Some monsters hold a character still for about 3 seconds
(Pester, Scare, Sigh of Death) and the game shows it nowhere, not even on the R key: these lines
let a log tell such a stun from a real wall.

### Join the Telegram group

You can also join the Uncle Farmer Telegram group to connect with other users.

Open **Help → Join Telegram group**, or use the link below:

[Join the Uncle Farmer Telegram group](https://t.me/+55NtoqsY7u1lMzNk)


## Things to know

Here are a few extra details that can help you maintain Uncle Farmer, protect your settings, and contribute translations.

### When Uncle Farmer cannot find the game

Some tools that clean or modify Mist World settings, such as `mwMod`, may remove the line that loads the Uncle Farmer agent.

If this happens, Uncle Farmer may no longer recognize the game.

To fix it:

1. Restart Uncle Farmer.
2. If it offers to reinstall the agent, accept.
3. If it does not, open **File → Settings → Install** and install the agent manually.
4. Restart Mist World so it loads the agent again.

### Backing up your settings

Your character settings, farming plans, scripts, and logs are stored in separate folders beside the application:

- `profiles` — Character settings and profiles.
- `plans` — Your saved farming plans.
- `scripts` — Scripts used by Uncle Farmer.
- `logs` — Log files.

You can copy these folders to another location to keep a backup. This is especially useful before making major changes or moving Uncle Farmer to another computer.

### Creating a translation

If you'd like to translate Uncle Farmer into another language, you can start with the provided translation template.

1. Open the `lang` folder.
2. Copy `unclefarmer.pot`.
3. Rename the copy using your language code, such as `fr.po` for French.
4. Open the new `.po` file in a translation editor or text editor.
5. Fill in the `msgstr` entries with your translations.
6. Run the following command from the project folder:

   `uv run python -m unclefarmer --strings`

Your translation should then appear in Uncle Farmer's **Settings → Language** list.

### Spanish and Turkish translations

Uncle Farmer includes Spanish (`lang\es.po`) and Turkish (`lang\tr.po`) translations. Game names
(the hearthstone, the storehouse, the Shard Broker, the Forger, the Gem Craftsman and so on) follow
the game's own Spanish and Turkish language packs, so they match what the game shows. Each Alt+letter
shortcut is the same letter as in English; when the translated word has no such letter, it is shown
in brackets at the end, for example `(&S)`. A box whose English letter is already used on its page in
Spanish or Turkish has no shortcut there. Trusted-player commands and script words stay in English,
because the bot only understands them that way.

### French translation

Uncle Farmer includes a French translation in `lang\fr.po`. Game names (maps, NPCs, items, skills,
the Storehouse, the Shard Broker and so on) stay in English: the bot's log lines name them in
English whatever the game's language pack, so the two always match. Trusted-player commands and
script words stay in English, because the bot only understands them that way.

### Urdu translation

Uncle Farmer includes an Urdu translation in `lang\ur.po`.

It uses Roman Urdu, meaning Urdu written with Latin letters rather than the Urdu or Nastaliq script.

Uncle Farmer also keeps wx in English left-to-right mode, so its interface does not switch to a right-to-left layout.


### Reacting to sounds in scripts

`sound_watch <ids>` changes the game's global watch filter; it persists until changed or the game
exits. `sound_mute <ids>` changes its mute filter, and so replaces the one list the game has, the
Sound Silencer's saved rules included, until that script ends: then the saved rules are put back, however
it ended (see the Sound Silencer). `sound_wait <ids> timeout=30` waits for a
new matching request and keeps Stop/Pause responsive. It uses a temporary connection subscription,
so it does not replace other sound listeners. A timeout sets `sound_received`
to false. Missing positions set `sound_positioned` to false.

```text
sound_wait 1000-1010 timeout=30
if sound_received
    say Sound {sound_id} requested
    if sound_positioned
        say Position {sound_x}, {sound_y}
    end
end
```

Use IDs observed in your game; the IDs above are an example. `sound_muted` describes muting at
request time. These commands observe requests, not proof that audio reached the speakers.
For sounds already playing, supported MUTE controls are changed immediately. The PCM hook also
silences subsequent signed-PCM writes without changing the game's sample buffer. Audio already
buffered in a device without a MUTE control may finish before silence begins.
