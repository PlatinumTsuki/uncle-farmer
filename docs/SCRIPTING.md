# Writing scripts: a guide

Ever wished your character could do more than just farm in one place? Maybe you want to visit different maps, restock your potions when supplies run low, or keep farming until you've collected enough items.

That's what scripts are for!

A **plan** handles ordinary farming: choose maps, set how long to farm, and add rules for when to stop. A **script** gives you more freedom. It's a list of commands that Uncle Farmer follows from top to bottom. You can make decisions, repeat tasks, visit shops between farming sessions, and react to what's happening in the game.

And here's the good news: **you don't need to be a programmer to write one.** If you can write a shopping list or follow a set of instructions, you're already familiar with the basic idea.

We'll start with something small and gradually build up to more powerful scripts. Every example in this guide can be copied directly into the script editor, so feel free to experiment as you learn.


## Sign in before a script

`login` is read from the first line only; it is refused anywhere else, inside a block included. Put it as the first command in a scheduled script: the schedule's selected character supplies the identity. `login "Character - S1"` or `login "Character - S2"` is also available when the script itself should name the character. Such a script runs in that character's game, whichever game is selected in the list, so **F5** and **Start** work for it with no game open, and while the selected game's bot runs (its Plan list stays open for choosing it). When that means logging the character in while another character of its account is on the same server, Uncle Farmer first asks whether to put that one out: **No** does nothing. When the character is in none, it uses the selected game if that one is at the login screen, else the one signed-out game; when there is none, it opens one game window and waits for its agent, and the script starts by itself once the window is there (**Stop** cancels the wait). In a game at the login screen, Uncle Farmer selects the saved character's server directly, then uses the saved sign-in and the real character list to select the matching character ID. The address is learned when the character is first seen and is shown read-only in Character Settings, Overview; no password is stored.

Started by hand, one window at most is opened for such a script. If that window is closed, taken by another character or not ready after 5 minutes, or if another character of the same account comes into a game on the same server meanwhile (logging in would put it out), the script isn't started and Uncle Farmer says why. While that character's game runs something else, or the character is logged out for a while in another game than the selected one, the script isn't started either. The **Pause** key pressed again where you pressed it stops the script, even when it runs in another game, or cancels the wait.

The command stops safely if the character has not been seen before, its saved account or server is unavailable, or more than one game is signed out.

## 1. Your first script

Let's get your first script running! We'll start with a simple task: travel to a farming map, fight monsters for ten minutes, and then return home.

**Creating your script**

1. Open the **Plans** tab and press **New script**.
2. Give your script a name, such as `My first script`.
3. Replace the example text with these three lines:

        travel "Wolf Prairie"
        farm minutes=10
        hearthstone

4. Press **F5** to check your script. If you see "The script reads correctly", Uncle Farmer has understood every line.
5. Press **Ctrl+S** to save your script, then press Escape to close the editor.
6. On the **Bot** tab, choose `My first script (script)` in the Plan box and press **Start**.

**What will happen?**

Uncle Farmer follows the commands in order:

- `travel "Wolf Prairie"` sends your character to Wolf Prairie.
- `farm minutes=10` starts farming and stops after ten minutes.
- `hearthstone` sends your character home.

That's it! You've just created and run your first script.

It might be short, but you've already learned the most important idea behind scripting: give the bot a series of instructions, and it follows them one by one.


## 2. The rules of writing

Before we start making scripts do interesting things, let's get familiar with a few simple rules. Don't worry, there aren't many!

**One command per line**

Each line contains one command. The first word tells Uncle Farmer what to do, and the rest provides the details.

For example:

    travel "Wolf Prairie"
    farm minutes=30
    hearthstone

The bot reads these commands from top to bottom, one line at a time.

**Add notes with `#`**

You can leave yourself reminders or explanations inside a script. Start a note with `#`, and Uncle Farmer will ignore everything after it on that line.

    # Farm the wolves before dinner
    farm minutes=30    # Half an hour should be enough

Notes are useful when a script gets longer or when you want to remember why you added a particular command.

**Put names with spaces in quotes**

If a map, item, or other name contains spaces, wrap it in quotation marks.

    travel "Wolf Prairie"

Names containing only one word don't need quotation marks. A name with an apostrophe, such as `Mary's Shop` or `Dragon's Blood`, needs none either: write `talk Mary's Shop`. If you do quote it, use double quotation marks: `talk "Mary's Shop"`.

**Uppercase and lowercase don't matter**

Commands aren't case-sensitive. That means `Farm`, `farm`, and `FARM` all mean the same thing.

Choose whichever style you find easiest to read. The examples in this guide use lowercase commands.

**Use indentation to keep things tidy**

Spaces at the beginning of a line are ignored by the bot. However, indentation makes it easier to see which commands belong together.

For example:

    repeat
      farm minutes=30
      hearthstone
    end

The two spaces before the commands inside `repeat` are there for readability. You can use indentation to make longer scripts easier to follow.

**Close your blocks with `end`**

Some commands, such as `repeat`, `if`, and `while`, can contain other commands underneath them. These groups of commands are called **blocks**.

Every block needs a matching `end` to tell Uncle Farmer where that group finishes.

    repeat
      farm minutes=30
      say farming session finished
    end

Think of `end` as the closing marker for a group of instructions. Without it, the bot won't know where the block finishes.

That's all you need to know about the basic writing rules. With these in place, you're ready to start giving your character more interesting instructions!


## 3. Going places

Before your character can start farming, they need to get somewhere! Uncle Farmer has two commands for traveling: `travel` and `go`.

Both can take your character to different maps, but they work a little differently.

### Using `travel`

The `travel` command works out the entire route for you. It can handle walking, cable cars, airships, and teleport circles.

It follows the character's Travel settings, so it uses teleport stones and the hearthstone from the bag only when **Use teleport stones and the hearthstone from the bag in routes and when stuck** (Advanced, Travel) is ticked. The `hearthstone` command and `end_at hearthstone` are different: you wrote them, so they use the hearthstone whatever that box says.

Here are the available forms:

    travel <map>                 go to a map from anywhere
    travel <map> at <x>,<y>      go to a map and to a cell on it
    walk <x> <y>                 walk to a cell on the map you're on

You can identify a map by its name or its number.

For example:

    travel "Orcus Tribe"
    travel 5301
    travel "central plains" at 220,215

The last example takes your character to a specific cell on the map instead of simply arriving somewhere on it.

When a walk gets stuck (`walk`, or the last stretch of `travel` or `go`), the bot says which cell it couldn't get to and where your character stopped, and the script goes on with its next line.

### What if two maps have the same name?

Some maps share names ("Fertile Wilds" is two maps). A name that more than one map has is never guessed: the line stops with "unknown map (or several share that name; use the number)". Write the map number instead, or the name with its number in brackets, as the map list inside the plan editor shows it: `farm map="Fertile Wilds (1062)"`.

You can find each map's number in brackets in the map list inside the plan editor.

A name that has brackets of its own, such as "Tiger Mountain (tutor and pupil)", is taken as it is when only one map has it.

### Using `go`

The `go` command uses the same walking assistant available in the main window:

**Run → Walk to**, or press **Ctrl+W**.

It follows the same route as `travel` - the very same calculation, over the same settings and the same bag - but there's an important difference: your character rides their fastest Swift fusion beast for the entire journey. **Show the route** in the **Walk to** window reads that route before you press **Go**.

That includes towns and areas filled with monsters. Your character won't stop to fight along the way. Potions still keep your HP up, so the journey can continue without getting distracted by battles.

One difference from the **Walk to** window: `go` never walks into a [danger zone](USER_GUIDE.md#danger-zones) (a poison swamp or a lava lake), even when you are protected, since the script carries on and nothing would watch your character there. It stops at the zone's edge and says why. A cell too far inside the zone to be reached from open ground (the middle of the swamp) stops the script with the reason, as any cell that can't be reached does.

Here are the available forms:

    go <map> [at <x>,<y>]              go to a map (and a cell on it)
    go <map> at <x>,<y> to <npc>       go to a map and walk up to an NPC standing near x,y
    go dungeon <name>                  walk up to a dungeon's entrance NPC
    go dungeon <name> talk             ...and open its menu there

For example:

    go dungeon "Nether Cave" talk
    go "Lifting Platform No. 1" at 10,75 to "Nether Cave"

The first example takes your character to the entrance of Nether Cave and opens the NPC's menu.

The second takes your character to Lifting Platform No. 1, then walks up to the NPC named Nether Cave near the specified coordinates.

### Finding dungeon entrances

Uncle Farmer keeps a list of the dungeons it knows about. You can find this list in the **Walk to** window, including dungeons whose entrances haven't yet been seen in the game.

This makes it easier to send your character to a dungeon entrance without having to work out the route yourself.

Whether you're heading to a farming map, crossing a dangerous area, or visiting a dungeon, these commands help get your character where they need to be.


## 4. Farming

Now that your character knows how to get around, it's time to put them to work!

The `farm` command starts a farming session. You can use it on the map you're currently visiting, or tell it to travel to another map first. You can also decide how long to farm, which monsters to target, and when to stop.

### Starting a farming session

The simplest form is:

    farm

On its own, `farm` fights on the map you're currently on, using the map's whole monster area. It keeps going until a stop rule or the Stop key ends the run.

You can also add options to customize the session.

### Choosing where to farm

Use `map=` to send your character to a particular map before farming.

    farm map="Wolf Prairie"

You can identify the map by its name or number, just like with the `travel` command.

`map=best` picks the map when the line runs: the best field map for the character's level at that moment (monsters from 9 levels below to 5 above it, the highest first). The log says which map it chose, so a script that runs every day follows the character as it levels up. Only fields whose monster levels Uncle Farmer knows can be chosen, which is a few of them (from about level 25 to 95): for a character below or above them the script stops with "no farming map fits level N", and the line should name a map.

    farm map=best

### Setting a farming limit

You can decide when a farming session should finish by setting a time limit or a kill target.

    minutes=<N>    stop farming after N minutes
    kills=<N>      stop farming after N kills

For example:

    farm map="Wolf Prairie" minutes=30
    farm kills=200

The first example farms Wolf Prairie for 30 minutes. The second stops after 200 kills.

A number of minutes can't be negative, and a number of kills is a whole number of 0 or more; with 0 or neither, the limit is off. Uncle Farmer refuses anything else when it checks the script.

### Choosing a patrol pattern

By default, the bot wanders around the map at random. You can change this with `patrol=`.

    patrol=<random|full|quick|short|points>

Here is what each option does:

- `random` wanders around randomly. This is the default.
- `full` follows a patrol loop that passes close to every spot on the map.
- `quick` follows a second ready loop that passes close to most spots. It is usually shorter than `full`, but not on every map.
- `short` takes the shortest lap that keeps nearly the whole map within 40 walking steps. This is especially useful in mazes, such as turkey cave.
- `points` goes round your own points, in order, then from the first again. Give them with `points=`, up to 10, each as `x,y`, separated by semicolons. `points=` alone means `patrol=points`.

When using a patrol loop, monsters more than 40 walking steps away are left alone until the next lap brings your character close enough.

For example:

    farm map="Wolf Prairie" patrol=full
    farm map="Margit Rainforest" points=120,80;150,90;180,140

### Keeping out of a part of the map

Use `nogo=` for circles the bot keeps out of: no monster inside one is looked for, and the patrol
never heads into one. A monster that attacks your character from inside is still fought. Each circle
is `x,y,radius`, separated by semicolons.

    farm map="Margit Rainforest" nogo=26,219,45

### Limiting the farming area

Sometimes you only want to farm in a particular part of a map. Use `area=` to define a rectangular area where the bot is allowed to fight.

    area=<x1>,<y1>,<x2>,<y2>

The four numbers describe the rectangle using two coordinate points: `x1,y1` and `x2,y2`. Monsters outside this rectangle are ignored.

For example:

    farm map="central plains" area=180,150,240,210

This sends your character to central plains and limits farming to the rectangle defined by those coordinates.

### Controlling which monsters to fight

Sometimes you don't want your character fighting everything in sight. You can use `only=` and `skip=` to choose which monsters to target.

    only=<names>    only fight monsters whose names contain one of these
    skip=<names>    never fight these monsters

You can provide several names by separating them with `|`. Put the names inside quotation marks.

For example:

    farm kills=200 only="wolf|fox"

This only targets monsters whose names contain `wolf` or `fox`.

You can also use `skip=` to avoid specific monsters:

    farm skip="Boar King"

### Avoiding elite zones

Use `elites=` to decide whether your character should enter elite zones.

    elites=<fight|avoid>

- `fight` allows your character to enter elite zones.
- `avoid` keeps your character out of them.

For example:

    farm map="Orcus Tribe" elites=avoid

### Boss zones

Some maps have a zone where a field boss may appear. `bosses=` decides when your character keeps out of it.

    bosses=<seen|avoid>

- `seen` (the default) farms the zone like the rest of the map, and keeps out of it while a boss is around: from the moment one is seen until the game says it died, or after 5 minutes on that map without seeing it.
- `avoid` always keeps out of the zone.

For example:

    farm map="Flame Cave" bosses=avoid

Dungeons and other special maps always keep out of their boss zones.

### Stopping when a condition is met

You can use `until=` to stop farming as soon as a condition becomes true.

    farm map=5301 until=bag("Large Red Potion") < 20

This example stops the farming session when your bag has fewer than 20 Large Red Potions.

**Important:** `until=` takes everything after it as its condition, so it must always be the last option on the line.

A `farm` line whose `until=` condition is already true when the script reaches it is skipped, with no trip to the map: the log says "not farming ... is already true". If ten `farm` lines in a row are skipped that way (a `repeat` with nothing left to farm), the run stops.

`drop_left` is the minutes of the day's drop time left (the game gives 7 hours a day), or -1 until the character sheet has said. It lets two maps share one day, kept across restarts:

    farm map=5361 until=drop_left >= 0 and drop_left <= 240
    farm map=5281

The first line farms Underwater World until 4 hours of drop time are left, the second farms Margit Rainforest for the rest. Started again later in the day, the script skips the first line once its share is used up. Write `drop_left >= 0 and` first, so that an unknown drop time (-1) is never taken for a used-up share. The plan editor writes these lines for you (**A share of the day's drop time** on a spot).

### Combining farming options

You can combine the options in any order, as long as `until=` comes last.

For example:

    farm map="Wolf Prairie" minutes=30 patrol=full
    farm kills=200 only="wolf|fox" elites=avoid
    farm map=5301 until=bag("Large Red Potion") < 20

Each example combines different options to control the farming session.

When a `farm` line finishes, the script moves on to the next line. If you don't set `minutes=`, `kills=`, or `until=`, farming continues until the entire run is stopped.


## 5. Stopping well

A good script needs to know when to stop and what to do afterward. Maybe you've run out of potions, reached your kill target, or simply spent enough time farming for the day.

Uncle Farmer gives you several ways to control how a run ends.

### Setting automatic stop rules

Use `stop_when` to tell the bot when it should end the run.

    stop_when <condition> : <message>

A stop rule keeps watching for its condition, even in the middle of a fight. Once the condition becomes true, the run ends.

It's best to put your stop rules near the top of the script so they can watch the entire run.

For example:

    stop_when bag("Large Red Potion") < 10 : out of red potions
    stop_when clock == "23:00" : bed time
    stop_when minutes >= 120 : two hours are enough

The message after `:` is written in the log and spoken aloud, so you'll know why the run stopped.

### Stopping immediately

Sometimes you don't need to wait for a condition. You can use `stop` to end the run right away.

    stop <message>

For example:

    stop reached the end of the task

The message is optional. This command ends the run immediately and moves on to the run's ending behavior.

### Closing the game and starting again

A script can close its game, open it again, log in and start itself over, for a game that has grown slow after many hours, for example.

    restart_game
    restart_game max=<N>

The game closes as with its close button, a new one is opened and logged in to, and the script runs again **from its first line**: its own values, the counts of each farm (`farm minutes=`, `kills=`) and `keep_drop` start again. What the run keeps carries over: where it started, what was already in your bag, the **Before farming** list (not done again) and its results, which are added up. Nothing of the end is done first: no `on_stop`, no **After farming** list, no walk to an end place. A scheduled run stays that schedule's run.

So that a script can't restart for ever, a character gets 3 restarts per game day by default; `max=` allows 1 to 5 (the count is shared by all `restart_game` lines). These are apart from the restarts of a lost game. It needs **Open the game again** ticked in **File → Settings → Farming day**, and an account the bot can log in to by itself.

The line is passed over, with the reason said once, and the script goes on: in a dungeon or a wedding hall, while something is attacking, in `on_stop`, in a Before or After farming step, in a character chain or an Arnebia transfer, when the setting is off, when the account isn't known, or when the day's limit is reached. **Stop** on that game, or **Stop every bot**, while the game is closing keeps it closed; once it is closed and waits to be opened again, only **Stop every bot** does.

A `restart_game` line outside any condition runs again each time the script starts over, until the limit is reached. Put it behind a condition of your own, for example:

    if minutes >= 240
      restart_game
    end

### Choosing where the run ends

Use `end_at` to decide where your character should go when the run finishes.

    end_at <where>

This applies regardless of what ends the run: a stop rule, the end of the script, the drop time, a full bag, the last death, or broken gear.

Put this command near the top of your script.

Here are the available destinations:

    end_at start                         return to where the run started (the default)
    end_at 1041 at 200,205               go to a map and a specific spot on it
    end_at hearthstone                   return home using the hearthstone
    end_at safe                          go to the nearest map where no monsters spawn
    end_at here                          stay where you are

There is one special detail about `start`: if the run began on a map where monsters spawn, the bot ends on the nearest map without monsters instead (only while **End on a map without monsters when the run began in a dungeon, at an unread place or where monsters spawn**, in Character, Advanced, Travel, is ticked, as it is by default: unticked, it stays where it is and says so; `end_at safe` is always done, whatever that box says). To reach a map without monsters the bot uses the hearthstone first while **To end on a map without monsters, go home with the hearthstone first** (Character, Travel and pets) is ticked, and walks otherwise. If returning to the starting location fails for any reason, it also ends there.

### Saving some drop time for later

You can use `keep_drop` to finish the run while some of the day's drop time is still available.

    keep_drop <minutes>

For example:

    keep_drop 60

This tells the bot to end the run while an hour of the day's drop time remains. The bot may continue running for a few minutes after leaving the monsters.

A `farm` line on a dungeon spends no drop time, so neither this nor the daily stopping time holds it. In a script that has dungeons too (a `dungeon` line, or a farm on a dungeon), the drop time or the daily stopping time doesn't end the run: the public farms are skipped from then on, a loop with one of them has one last turn, and the dungeons are still done. A `follow` line still ends the script there. The secret room does spend drop time, so past either limit a farm on a dungeon makes no share trip and no practice there.

This setting applies to the current run only and takes priority over your character's own **Drop time to save** setting under **Character → Settings → Fighting**.

You can also configure the same setting in a plan's **When to stop** page.

### Stopping before the next level

You can use `keep_level` to end the run before the character reaches its next level.

    keep_level <experience>

For example:

    keep_level 100000

This tells the bot to go somewhere safe and end the run once the next level needs less than 100,000 experience. The character sheet gives that number, and the bot reads it after every kill. Inside a dungeon it only says so, since leaving would lose the visit; and it doesn't go into an experience dungeon once the next level is that close. `keep_level 0` means no such stop for this run.

This setting applies to the current run only and takes priority over your character's own **Stop before the next level** setting under **Character → Settings → Fighting**. You can also set it on a plan's **When to stop** page.

### Running commands when the run ends

Use `on_stop` when you want the bot to perform additional actions at the end of a run.

    on_stop
      <commands>
    end

The commands inside this block run whenever the run ends, whether because of a stop rule, the `stop` command, or the end of the script.

For example:

    on_stop
      hearthstone
      say finished with {kills} kills
    end

This sends your character home and writes the number of kills to the log.

**One important exception:** `on_stop` does not run when you press the Stop key yourself. In that case, the bot simply releases all keys at once (and puts the Sound Silencer's list back if a script had muted sounds: see Sounds in the Quick reference).

When the stop leaves the character to you (`come`, `home`, HP staying low, a map too hard to farm), `on_stop` runs without its dungeons: a `dungeon` line or a farm on a dungeon in it is left out, and the log says so.

If the game is lost, or Uncle Farmer is closed, while the `on_stop` block is running, the run carries on later with what was left of that block: the script's own lines do not run again, and neither do the lines of `on_stop` that were already done. The line that was under way starts again from its beginning. Whatever ended the script (its end, `stop`, a stop rule, the daily stop, `come` or `home`) still ends the run the same way once `on_stop` is done. The same goes for the way to the end place that follows `on_stop`. A script with no `on_stop` carries on from the end of its lines in the same way. A command that is not safe to repeat, such as `buy` with a fixed number, buys that number again if it was cut in the middle, as it does in the body of a script.

There is one exception. When the script ended on a problem (a stop that is not one of your rules, the daily stop, `come` or `home`) and the game is then found frozen, the server dead, or the game already gone as the end began (even at the first check of `on_stop`), the problem was most likely a symptom of that. The run then carries on from where the script was, as it always did, and `on_stop` runs after it again.

The daily stop is there to stop the farming, so it never cuts an `on_stop` block that does not farm (a `farm` or `follow` line, in the block or in a `sub` it calls): the block goes on to its end, even when the stop time falls while it runs. A block that does farm is still held to the stop time. A stop time that fell while the block ran is not lost: whatever farming comes after it (for a script that is a step of the Before farming list, the farming of the run) is still stopped by it.

With these commands, you can decide not only when a script finishes, but also what happens when it does.


## 6. What the bot can read

Your script doesn't have to rely on fixed instructions. It can also check what's happening in the game and make decisions based on that information.

Uncle Farmer provides several built-in names and functions that you can use in conditions and in the `say` command.

### Checking your character's status

These names let your script check your character's health, mana, and level.

| Name | What it tells you |
|---|---|
| `hp` | Your current HP |
| `maxhp` | Your maximum HP |
| `hp_pct` | Your HP as a percentage |
| `mp` | Your current MP |
| `maxmp` | Your maximum MP |
| `mp_pct` | Your MP as a percentage |
| `level` | Your character's level |

**A note about MP and level:** These values come from the server's answer to the own-HP request, which is sent without a key from agent 39, and from your character sheet. Until the bot has received them, their values are `-1`, and `mp` and `mp_pct` are `-1` again when the last reading of your MP is more than two minutes old.

### Who your character is

One script can serve several characters by looking at who runs it:

| Name | What it tells you |
|---|---|
| `my_name` | Your character's name |
| `my_class` | Its class, in English: `Warrior`, `Orc`, `Assassin`, `Hunter`, `Mage`, `Elf`, `Priest` or `Witcher`; `""` when it can't be told |
| `in_gang` | `true` when the character is in a gang |
| `gang_id` | The game's number for that gang; `0` in no gang, `-1` when unknown |

    if my_class == "Priest" or my_class == "Elf"
      say I can heal
    end
    if not in_gang
      say no gang to go to
    end

The game doesn't give the bot the gang's name, so there is no value for it. Write the class with its capital letter. Avoid writing a character's name in a script you share with others.

If one of your scripts already uses one of these names with `set`, it keeps its own value. The same goes for `xp_left`, for the experience card's values and for those filled by `wait_text`, `read_menu` and `read_item`.

### Checking your location

You can also check where your character is currently standing.

| Name | What it tells you |
|---|---|
| `map` | The map's number |
| `map_name` | The map's name |
| `x` | Your current X coordinate |
| `y` | Your current Y coordinate |

### Tracking your farming progress

These values help you keep track of what your character has accomplished during the current run.

| Name | What it tells you |
|---|---|
| `kills` | The number of monsters killed during this run |
| `minutes` | How many minutes have passed since the run started |
| `clock` | The current time of day, such as `"21:45"` |
| `monsters` | The number of monsters currently around you |
| `arnebia_gained` | Arnebia gained during this run |
| `shards_gained` | Shards gained during this run |
| `xp_gained` | Experience gained during this run |
| `levels_gained` | Levels gained during this run |
| `contribution_gained` | Contribution gained during this run |
| `drop_left` | Minutes of the day's drop time left, -1 until the character sheet has said |
| `xp_left` | Experience the next level still needs, -1 when it isn't known or at the top level |

For `shards_gained`, every shard picked up counts, even if it was later thrown away.

`xp_left` comes from your character sheet, which the bot asks for again when its last reading is more than two minutes old. Write `xp_left >= 0 and` first, so that an unknown value (-1) is never taken for "almost there":

    stop_when xp_left >= 0 and xp_left < 100000 : almost the next level

If one of your scripts already does `set xp_left = ...`, it keeps its own value.

### The experience card

| Name | What it tells you |
|---|---|
| `card_bonus` | The extra experience of your experience card, in percent (`30` for a 1.3x card); `0` with no card |
| `card_paused` | `true` when the card is paused |
| `card_seconds` | The seconds the card has left; `0` with no card |

They come from your character sheet. As a script may use a card by them, an old reading is never taken: the bot asks the game for the sheet again when its last asking is more than 10 seconds old, and after `use`, `key` or a change of map. When they can't be told, `card_bonus` and `card_seconds` are `-1` and `card_paused` is `false`: when the game gives no new sheet, in a dungeon whose sheet shows no card (the game has shown none there while a card ran), and after your script used a card that the sheet hasn't shown yet (for up to the card's half hour, so that a second one is not used on top). So write `card_bonus == 0` for "no card", and `card_seconds >= 0 and` before a comparison:

    if card_bonus > 0 and not card_paused and card_seconds < 300
      say the experience card ends in {card_seconds} seconds
    end

### Reading a worn piece

`read_item` reads the description of a piece you are wearing, as the details key (G) does. With the default settings you don't hear the game's answer, as a run keeps the game's own speech off, so speak it with `say`:

    read_item "Sunfire boots"
    if item_found
      say {item_text}
    end

| Name | What it tells you |
|---|---|
| `item_found` | `true` if you are wearing such a piece |
| `item_text` | The game's description of it, or `""` when the game gave none |

Write the name as it is in your equipment, without the word an enhanced piece has in front of it. The whole name is looked for first, then a name holding what you wrote; with two alike, the first is read. Only worn pieces are looked at, a broken one too, and nothing is worn or taken off.

### Waiting for a line of the game

`wait_text` waits until the game says something, then lets your script decide what to do about it:

    wait_text "Requirements not met" timeout=10
    if text_received
      say the game refused: {text_line}
    end

Write the text in quotes, or a pattern between slashes (`/got [0-9]+ arnebia/`). Capital letters don't matter. It waits 30 seconds unless you give a `timeout`. The game's lines are in English, as the server sends them, whatever language your game shows.

The game often answers before your script reaches `wait_text`, so the lines since the command just before it count too, when that command is `talk`, `choose`, `use`, `key`, `hold` or `chat`:

    choose "Buy"
    wait_text "Requirements not met" timeout=10

Lines such as `wait`, `say`, `set` or `if` may stand between the two. After any other command (`farm`, `travel`, `buy` and the like), and with no such command before it, only lines that arrive once the script has reached `wait_text` count. A second `wait_text` goes on from the line the first one found.

By default it listens to the game only: the lines the game speaks and its announcements. `from=chat` listens to the players' chat lines instead, and `from=all` to both. Be careful with these two: then **another player can set your script going** by writing the text. Private messages are never read, and your own chat lines are not heard back.

| Name | What it tells you |
|---|---|
| `text_received` | `true` if such a line came, `false` if the time ran out |
| `text_line` | The line itself |
| `text_channel` | `said` (spoken by the game), `notice` (an announcement) or the chat room: `global`, `map`, `nearby`, `gang`, `team`, `international` or `private` (the private channel) |

### Checking what is around you

| Name | What it tells you |
|---|---|
| `boss` | The name of the nearest field boss in view, or `""` when there is none |
| `boss_dist` | How many tiles away that boss is, `-1` when there is none |
| `in_dungeon` | `true` inside a dungeon, `false` elsewhere |
| `bag_pct` | How full the bag is, by weight, as a percentage; `-1` until the character sheet has said |
| `deaths` | How many times the character died during this run |

The `near()` function tells you how far another player is:

    near("<player name>")

It gives the tiles to that player when they are in view (the whole name, in any case), and `-1` when they aren't. Mind the `-1`: `near("Tank") < 10` is also true when the tank is out of sight, and `boss_dist < 20` when there is no boss - write `near("Tank") >= 0 and near("Tank") < 10`, or `boss != "" and boss_dist < 20`. Each of these reads the game when it is used, so a `stop_when` rule with them reads it at every look. For example:

    if boss != ""
      chat team {boss} is here, at {boss_dist} tiles
    end
    if near("Tank") < 0
      say my tank is out of sight
    end

### Checking items in your bag

The `bag()` function tells you how many of a particular item you currently have.

    bag("<item name>")

For example:

    stop_when bag("Large Red Potion") < 10 : out of red potions

This checks whether you have fewer than 10 Large Red Potions.

### Using number functions

Uncle Farmer also provides a few useful mathematical functions.

| Function | What it does |
|---|---|
| `random(a, b)` | Returns a random whole number between `a` and `b` |
| `min(a, b)` | Returns the smaller of two values |
| `max(a, b)` | Returns the larger of two values |
| `abs(x)` | Returns the absolute value of a number |
| `round(x)` | Rounds a number |
| `int(x)` | Converts a value to an integer |
| `near("name")` | The tiles to that player in view, `-1` when not in view |

For example, `random(1, 10)` gives you a random whole number from 1 to 10.

### Comparing values

Conditions use comparison operators to check whether one value is smaller, larger, equal to, or different from another.

Here are the available operators:

- `<` means less than.
- `<=` means less than or equal to.
- `>` means greater than.
- `>=` means greater than or equal to.
- `==` means equal to.
- `!=` means not equal to.

You can also combine conditions using `and`, `or`, and `not`.

For example:

    stop_when hp_pct < 30 and monsters > 3 : too dangerous here

This stops the run when your HP is below 30 percent and there are more than three monsters around you.

These built-in names and functions give your scripts a way to respond to what's happening instead of simply following the same instructions every time.


## 7. Decisions and loops

So far, your scripts have followed commands in order. But what if you want the bot to make a choice? Or repeat a task several times without writing the same commands over and over?

That's where decisions and loops come in.

### Making decisions with `if`, `elif`, and `else`

The `if` command lets your script check a condition and choose what to do.

You can use `elif` to check another condition if the first one isn't true. If none of the conditions match, `else` provides a final alternative.

For example:

    if bag("Large Red Potion") < 50
      buy 200 "Large Red Potion"
    elif bag("Large Red Potion") < 100
      say potions are getting low: {bag("Large Red Potion")} left
    else
      say plenty of potions
    end

Here's how this script makes its decision:

- If you have fewer than 50 Large Red Potions, it buys 200.
- Otherwise, if you have fewer than 100, it reports how many are left.
- If neither condition is true, it reports that you have plenty.

Every `if` block needs a matching `end`.

### Repeating tasks with `repeat`

The `repeat` command runs a group of commands more than once.

You can give it a number to specify how many times to repeat the commands.

    repeat 3
      farm minutes=10
    end

This farms for 10 minutes, three times. The number is a whole number, 0 or more.

You can also use `repeat` without a number. In that case, it keeps repeating until something stops the run.

For example:

    repeat
      farm map="Wolf Prairie" minutes=20
      farm map="Orcus Tribe" minutes=20
    end

This sends your character to Wolf Prairie and Orcus Tribe in turn, spending 20 minutes farming on each map. Once both sessions finish, the script starts the cycle again.

### Repeating while a condition is true

The `while` command repeats a group of commands as long as a condition remains true.

    while kills < 500
      farm minutes=10
      say {kills} kills so far
    end

This keeps farming in 10-minute sessions until the kill count reaches 500 or more.

Unlike `repeat`, which can run a fixed number of times or continue indefinitely, `while` checks a condition to decide whether another repetition should happen.

### Leaving a loop with `break`

Sometimes you want to leave a loop early, even if it could keep running.

Use `break` to exit the loop you're currently inside. The script then continues with the command immediately after that loop's `end`.

For example:

    repeat
      farm minutes=15
      if clock >= "22:00"
        break
      end
    end
    hearthstone

This repeats 15-minute farming sessions, but leaves the loop once the time reaches 22:00. After that, the script continues to `hearthstone`.

With decisions and loops, your scripts can respond to changing conditions, repeat useful tasks, and stop at the right moment.


## 8. Your own values

So far, we've used information that Uncle Farmer already provides, such as `kills`, `hp_pct`, and `level`.

But what if you want your script to keep track of something of its own?

That's what `set` is for. It lets you store a value under a name you choose, then use that value elsewhere in your script.

### Creating your own values with `set`

The basic form is:

    set <name> = <value>

For example:

    set rounds = 0

This creates a value named `rounds` and gives it an initial value of `0`.

The name is written in small letters, with no spaces, and can't be one of the game's own values (`hp`, `kills`...) or `true` or `false`.

You can change that value later:

    set rounds = rounds + 1

Each time this command runs, the value of `rounds` increases by one.

Uncle Farmer checks the names you read when it checks the script: a name that is neither one of the game's values nor given by a `set` somewhere in the script (a typing mistake, or a capital as in `HP_PCT`) is refused, with its line. A name read before its `set` has run stops the script with "has no value yet".

### Displaying values with `say`

The `say` command writes a message to the log. You can include your own values, built-in values, and calculations inside `{ }`. Uncle Farmer works them out before displaying the message.

For example:

    set rounds = 3
    say round {rounds} done, {kills} kills, HP {hp_pct}%

### Putting it all together

Here's a small script that counts how many farming rounds have been completed:

    set rounds = 0
    repeat
      farm minutes=15
      set rounds = rounds + 1
      say round {rounds} done, {kills} kills, HP {hp_pct}%
    end

Each time a farming session finishes, the script increases `rounds` by one and reports the progress.

Your own values can be used anywhere the bot's built-in names can. This makes it easier to keep track of progress and build scripts that remember information as they run.


## 9. Blocks you can reuse

As your scripts get longer, you may find yourself writing the same group of commands more than once.

For example, perhaps you need to visit a shop and refill your potions whenever your supplies run low. Instead of writing those commands every time, you can put them together in a reusable block.

That's what `sub` and `call` are for.

### Creating a reusable block with `sub`

Use `sub` to give a group of commands a name.

    sub <name>
      <commands>
    end

For example:

    sub refill
      travel "central plains"
      buy 200 "Large Red Potion"
      buy 200 "Large Blue Potion"
    end

This creates a reusable block named `refill`. It contains the commands for traveling to central plains and buying potions.

Defining a block doesn't run its commands immediately. It simply gives that group of commands a name.

### Running a reusable block with `call`

Whenever you want to run the commands inside a block, use `call` followed by its name.

    call <name>

For example, `call refill` runs the commands inside the `refill` block.

### Putting it all together

Here's an example that checks your potion supply and refills it when necessary:

    sub refill
      travel "central plains"
      buy 200 "Large Red Potion"
      buy 200 "Large Blue Potion"
    end

    repeat
      if bag("Large Red Potion") < 30
        call refill
      end
      farm map="Wolf Prairie" minutes=30
    end

The script defines the `refill` block first. During the farming loop, it checks whether you have fewer than 30 Large Red Potions. If you do, it calls `refill` before continuing to farm.

This keeps your script shorter and makes it easier to update repeated tasks. If you ever want to change how the refill works, you only need to edit the block in one place.


## 10. Towns, shops and the storehouse

Farming isn't the only thing your character can do. Uncle Farmer can also visit NPCs, buy and sell items, manage your supplies, and use several in-game tools.

Let's look at what each command can do.

### Visiting and talking to NPCs

Uncle Farmer has two commands for interacting with NPCs:

    visit <kind or NPC name>     go to the nearest NPC of a kind and open its menu
    talk <NPC name>              walk up to an NPC and open its menu
    choose <text>                pick the menu entry that contains this text
    read_menu <text>             read a line of the open menu without choosing it

The `visit` command looks for the nearest NPC of a particular kind and opens its menu. The `talk` command lets you approach an NPC by name.

Once a menu is open, use `choose` to select an entry containing the text you provide.

For example:

    visit storehouse
    choose "item storage"

You can use `choose` to interact with menu entries that aren't handled by a dedicated command.

**Important:** If the requested menu entry isn't there, `choose` stops the run. This prevents your script from blindly selecting something else or continuing when the expected option is missing.

#### Reading a number from a menu

`read_menu` looks for a line of the open menu holding a text and reads it, without choosing anything and without pressing a key:

    read_menu "Contribution"
    if line_found and line_number >= 500
      say enough contribution: {line_text}
    end

| Name | What it tells you |
|---|---|
| `line_found` | `true` if the menu has such a line |
| `line_text` | The words of that line, its entries separated by `;` |
| `line_number` | The first number on that line, `-1` when there is none |

Write the text as for `choose`, or a pattern between slashes. When the line holds several numbers, put a group in the pattern around the one you want: with `/Level ([0-9]+)/` or `/costs ([0-9]+) arnebia/`, `line_number` is the number in the group. Commas between thousands are read (`1,234` is 1234); a number written with spaces needs a group, such as `/Price ([0-9 ]+)/`. When two lines hold the text, the first is read. A line that isn't there doesn't end the run: `line_found` is `false`, and the log says so.

### Buying, selling and managing storage

These commands handle common shopping and storehouse tasks:

    buy <count> <item>           buy from the nearest shop that sells it
    sell <item> [count]          sell to the NPC that buys it (all of them if no count)
    withdraw <count> <item>      take items out of the storehouse
    deposit <item> [count]       put items into the storehouse (all of them if no count)
    restock                      top up your supplies now, as set in Bag and supplies

For `sell` and `deposit`, leaving out the count means the bot handles all available items.

`buy` buys what you write: it is an order, and it does not hold back your arnebia reserve. `restock` is the supply restock of Bag and supplies: it buys potions only with the arnebia above your reserve (the box *Never spend arnebia below*), says so when that is why it buys fewer or none, and leaves the rest to **Stop when the potions run out**.

The `buy`, `sell`, `withdraw`, and `deposit` commands take care of finding the right NPC, selecting the correct menu entries, and entering the quantity for you.

### NPC types recognized by `visit`

You don't always have to provide an NPC's exact name. The `visit` command recognizes these kinds:

- `storehouse`
- `potions`
- `grocer`
- `bank`
- `blacksmith`
- `forger`
- `gem_craftsman`
- `artificer`
- `shard_market`
- `fish_buyer`
- `herb_buyer`
- `ore_buyer`

For example:

    visit potions

This visits the nearest NPC of the `potions` kind and opens its menu.

### Using the Gem Maker and Equipment Enhancer

If you've configured these tools in Uncle Farmer, you can run them directly from a script.

    gem_maker          run the Gem Maker as set up in Tools
    gem_maker check    only look: walk there, read the menus and prices, change nothing
    gem_breaker        run the Gem Breaker as set up in Tools: this can't be undone
    gem_breaker check  only look: say what would be broken, break nothing
    potion_maker       make and fuse potions as set up in Tools, Potion Maker
    potion_maker check only look: read the Pharmacist's fees, make and buy nothing
    craft_equipment    craft the list set up in Tools, Craft equipment
    craft_equipment check  only look: read each line's fee at the artisan, craft and buy nothing
    enhance            run the Equipment Enhancer as set up in Tools
    enhance check      only look

The `check` options let you inspect what the bot would do without actually running the tool's actions.

### A script with its own Before and After steps

A farming script normally gets the character's **Before farming** and **After farming** lists (Character settings → Triggers) run around it. A script that does those steps itself says so at the top, and the lists then don't run a second time:

    triggers off

**Run → Autopilot** writes the day this way when you choose "One script of the day": the Before steps first, then the farming, then the After steps inside an `on_stop` block (which runs when the farming ends by itself or at the daily stop, never after you press Stop). If the game is lost while those steps run, the day carries on with the steps that were left, without farming again.

A saved script used as a step of those lists is a script like any other. If it uses `sound_mute`, the mute lasts to the end of that step, and the Sound Silencer's saved list is put back then: the next step and the farm that follows hear the saved list again, not the step's mute (see "Sounds" for how to mute a whole run).

### Running daily chores

The `chores` command runs the daily chores configured under **Tools → Daily chores**.

    chores                         run the configured daily chores
    chores check                   only look
    chores only=bank,donation      run just those chores

Each configured chore is performed once per game day.

You can use `only=` to choose which chores to run. The available names are:

- `bank`
- `pet_rebirth`
- `donation`
- `construction`
- `firing` (the daily shot of each turret the character keeps)
- `feed`
- `contribution_chests`
- `secret_room`

For example:

    chores only=bank,donation

This runs only the bank and donation chores.

### Losing experience

The `lose_xp` command dies to guards on purpose, as set under **Tools → XP loser**, until the next level needs at least the experience you set (a goal in total: a line that finds it already reached does nothing), or until it has lost as much as you set (in that mode every pass loses the amount again: each time the line runs, whether in a loop, in a second run of the script or on the next day of a schedule). Where it dies, at the nearest village or at the nearest guard, is that window's choice too. It also stops when the level can't reach the goal and, if you ticked it there, when a death costs too little. With **as much as is worth it**, the bot sets the goal and the number of deaths itself: it stops where a death would take less than 0.05% of the level.

    lose_xp          die to guards until the goal is met
    lose_xp check    only read the experience and look for guards; nothing changes

It switches the PK mode to all mode while it runs and puts it back at the end. No potions, heals or fighting back while it waits to die. It stops at the goal, after the most deaths you allow, or when dying no longer costs experience.

### Gathering and selling collections

The `gather` command handles fishing, mining, or herb collecting according to your settings under **Tools → Gathering**.

    gather          gather using the configured settings
    gather check    only look at the planned gathering actions

Gathering works in the gang's area once per game day, then outside that area. The character fights back when needed and sells the collection afterward: with **Items with no rule: touch only what this run picked up** ticked in the character's settings (it is off until you tick it), an item you never set a rule for that was already in the bag when the run began stays there. A rule you chose for an item always applies.

The `gather check` option only looks at the skill, the gang area's entrance, and the place the bot would use.

To ask the officers ticked in **Tools, Hunting bounties** for what they pay, use `bounties`, or `bounties check` to only read their menus.

If you want to sell the gathered items separately, use:

    sell_collection              sell the character's gathering type
    sell_collection fish         sell only fish
    sell_collection all          visit all three types of buyer

The available types are `fish`, `ore`, and `herb`. If the character has no gathering skill and no type is specified, the bot chooses buyers for the goods it recognizes in the bag.

`sell_collection` sells the bag as it is, whatever came into it and whenever: the limit to what the run gathered applies only to what `gather` sells and stores by itself.

To buy collection items at the player market instead, as set in **Tools, Buy collection items** (the items, the most gold coins a unit, the day's count, and what to do afterwards), use:

    buy_collection               buy, cheapest first, up to the day's count
    buy_collection check         only say what it would buy

It sells what it bought to the buyers of those items (not only the character's own gathering type) when the tool says so, and the day's count is kept for each character until 00:00 GMT.

### Managing shards and your bag

Uncle Farmer also provides commands for handling shards and following your bag manager's settings.

**Selling shards**

    sell_shards

This sells the shards that your bag manager says to sell, using the nearest Shard Market. If the current city has a Shard Market, it uses that one.

This is the same action as **Sell shards now** in the game's menu under the Games list.

**Cleaning your bag**

    clean_bag

This throws away the items on your bag manager's throw-away list, while keeping anything protected by its rules. It only handles the items on that list and nothing else.

This is the same as **Clean the bag now** in the game's menu.

**Updating shard prices**

    update_shard_prices

This reads the prices from the nearest Shard Market and updates `data/shards.json`.

Only prices that the market menu both displays and sends are kept. Other prices remain unchanged.

This is the same as **Update shard prices** in the game's menu.

**Storing items**

    store_items

This puts items from your bag into the storehouse according to your bag manager's Store list. It respects the items each rule says to keep and does not store anything else.

This is the same as **Store items now** in the game's menu.

`restock`, `sell_shards`, `clean_bag`, `update_shard_prices`, `store_items`, `heal`, `hearthstone` and `manage_team` take nothing after them, and neither do `break`, `else`, `end` and `on_stop`. The check refuses a line like `clean_bag check`: there is no "check only" for these commands, and the work would be done for real.

### The player market

These run the same work as **Tools, Market searcher and buyer**. The bot walks to the nearest
marketplace when its menu isn't open.

    market scan
    market scan sellers

Reads every category, all pages, and makes the market list (what is for sale, by category).
`sellers` also looks up each lot's seller: slow the first time, quick afterwards, because every
seller seen is remembered.

    market search item="Lesser Blood"
    market search item="Lesser Blood | Worthless Blood" cheapest max=10
    market search item="Bow" category=weapons pages=5

Finds lots whose name holds any of the names. `cheapest` reads in price order and stops at the
first page whose lots all cost more than `max` a unit. `category=` is one of weapons, helmets,
hangings, shawls, armors, belts, shoes, pant legs, handwears, rings, other equipments, materials,
collections, usable items. Without it the category comes from the market list (all goods when
the item isn't on it). `pages=` reads at most that many pages.

    market search mylist
    market search mylist pages=5

Looks for every item of the window's **My list** at once: each category they are in is read
once, cheapest first, and each item keeps its own most a unit. `pages=` counts in each category.

    market seller 1234
    market seller 1234,5678 category=materials

Finds every lot those sellers have on sale. A player can have at most 10 lots at once, so the
search stops as soon as all 10 of each seller are found.

    market buy item="Lesser Blood" count=20 max=10
    market buy item="Lesser Blood" count=20 max=10 cap=150 check

Buys 20 Lesser Blood from the cheapest lots at 10 gold coins a unit or less. Nothing asks before
buying, so `item=` must be the item's whole name ("Small Red Potion" never buys a "Pet Small Red
Potion"; for equipment, `item="Name (quality)"` takes that quality only), and `count=` and `max=`
must both be written, `check` included. To buy at any price, write `max=0` yourself; leaving `max=`
out is refused. To accept lots whose name only holds your words, add the word `partial`
(`market buy item="Potion" count=5 max=20 partial`). `cap=` stops before
more than that many gold coins are spent in all. `check` finds the lots and says what it would
buy, without buying. A lot still in its first hour on display is never bought.

`market search` and `market buy` with nothing after them run the window's own search and the
lots ticked there.

### The arnebia transfer

    transfer give
    transfer take

One half of a lap of **Tools, Arnebia transfer**, as set in its window: `give` is the payer's
(buy, enhance, put in the Soul Storehouse), `take` the main character's (take out, break down,
break the crystals, sell the shards). Each refuses to run as another character, or when the two
characters are on different servers (the Soul Storehouse is not shared between them). The window
runs both, lap after lap; a script is for doing one half by hand.

### Entering a dungeon

The `dungeon` command runs the cave configured under **Tools → Dungeons**.

    dungeon                       run the configured cave
    dungeon Spider cave           run Spider cave instead of the configured cave
    dungeon Bottomless pit        the caves are Spider cave, Scorpion Cave, Bottomless pit and White Bone Cave
    dungeon check                 only look at what is short and which cave it would enter

A character enters one cave per game day. The bot checks supplies first, then spends all 15 minutes inside.

You can use a different cave name after `dungeon` to choose that cave instead of the one configured in the window.

### Exploring NPCs and maps with `survey`

Sometimes you need to know what NPCs are available, where they stand, or what their menus contain. The `survey` command lets Uncle Farmer explore maps and collect that information directly from the game.

Here are the available forms:

    survey cities                the towns and villages only
    survey all                   every map the game's data puts NPCs, a town, a dungeon entrance or a
                                 transport on - not the plain farming fields - looking only round them
    survey everything            every map you can walk out of, farming fields too (it can take days)
    survey <map>                 one map
    survey here                  the map you are on, even one you can't walk to (your gang's base, a dungeon)
    survey <any of these> brief  only each NPC's first menu: much quicker, and nothing in a menu is pressed

**What does a survey collect?**

A survey walks each map so every part of it comes into view. It records:

- Every NPC, including the game's own description of it.
- Every kind of monster, including its level.
- Each NPC's menu and the information available through it.
- With the newest agent, the game's own numbers for them: what the NPC looks like, the name the server gave it, and which service its menu belongs to.

When reading menus, the bot only presses entries that show more information. It never selects an entry that buys, sells, takes, teleports, enters, or confirms.

Some NPCs or objects respond with a spoken line instead of opening a menu. For example, they might say "Requirements not met". The bot saves that line too.

**Where is the survey data saved?**

Each map is saved to the `survey` folder as soon as the survey finishes there. This means you can stop and start the survey again later, and it will pick up where it left off.

The bot travels from one map to the nearest map.

**How does the bot travel during a survey?**

The bot rides the Swift fusion beast for the entire journey, just like the walking assistant. It never stops to fight. It outruns anything that attacks it, while potions keep its HP up.

If your character dies, the bot sends them back to the map they were on.

A survey can cover a lot of ground, so make sure you use a character strong enough to handle the maps it visits.

One more detail: the day's farming stop, which happens before the drop-time reset, does not end a survey because the bot isn't farming during it.

With these commands, your scripts can do much more than fight monsters. They can handle everyday tasks, manage supplies, interact with NPCs, and even gather information about the game world.


## 11. Keys

Most of the time, Uncle Farmer handles movement, farming, potions, and menus for you. You won't need to press keys manually.

However, there may be times when you want your script to press a particular key, hold it down, or wait before continuing.

### Pressing and holding keys

Here are the available commands:

    key <key>                 press a key once
    key <key> <milliseconds>  press and hold it that long
    hold <key> <seconds>      hold a key down
    wait <seconds>            do nothing for a while
    heal                      drink an HP potion now

The `key` command normally presses a key once. You can also give it a duration in milliseconds to hold the key for that long.

The `hold` command uses seconds instead, from 0 to 86400, and holds one key (not a combination such as `lctrl+a`). `key`, `hold` and `wait` don't take negative numbers.

The `wait` command pauses the script for the number of seconds you specify. It doesn't perform any action during that time.

The `heal` command tells the bot to drink an HP potion immediately.

### Available key names

You can use the following key names:

- Letters and digits.
- `.`, `,`, `;`, `/`, and `space`.
- `enter`, `esc`, and `tab`.
- `f1` through `f12`.
- `up`, `down`, `left`, and `right`.

You can also combine keys, such as:

    key lctrl+alt+down

This presses the left Ctrl and Alt keys together with the Down arrow.

Uncle Farmer checks the key names when it checks the script: a name the game has no key for, such as `key banana`, is refused before anything runs.

Most scripts won't need these commands because Uncle Farmer already handles farming, potions, travel, and menus automatically. Use manual key commands when you need to control a key directly.

### Skills of the second page

The game's skill keys have two pages (Caps Lock turns them). To use the skill on a key of the second page, write `page2+` before the key:

    key page2+j
    key page2+alt+j

`shift`, `alt` and `lctrl` can go with it. The page you see stays as it was: when the bot presses skills as their slots (the current agent) nothing turns, and otherwise it turns to page 2, presses the key and turns back. With `shift`, which is always pressed on the keyboard, the page turns and turns back whatever the agent. It works only for the game's skill keys (a script that asks for another key is stopped at that line), and not with `hold`. If the page can't be turned, nothing is pressed and the script stops there.


## 12. Complete examples

You've now learned the main commands and how to combine them. Let's put them to work!

The following examples cover common scripting tasks, from farming across multiple maps to managing supplies and tracking progress.

You can copy any of these examples into the script editor and try them out.

### Farming on two maps with stop rules

This script alternates between two farming maps. It also stops at 11 PM or when your red potions run low.

    # Wolves and orcs, until 11 at night or the potions run low.
    stop_when bag("Large Red Potion") < 15 : out of red potions
    stop_when clock == "23:00" : bed time

    on_stop
      hearthstone
    end

    repeat
      farm map="Wolf Prairie" minutes=30 patrol=full
      farm map="Orcus Tribe" minutes=30 elites=avoid
    end

The script starts by setting two stop rules. If either condition becomes true, the run ends.

The `on_stop` block sends your character home when the run ends. Otherwise, the `repeat` loop keeps alternating between Wolf Prairie and Orcus Tribe.

### Farming, refilling, and returning

Running out of potions in the middle of a farming session can interrupt your plans. This script checks your supply and refills when needed.

    sub refill
      buy 200 "Large Red Potion"
      buy 100 "Large Blue Potion"
    end

    stop_when clock == "22:30" : evening is over

    repeat
      if bag("Large Red Potion") < 40
        call refill
      end
      farm map=5301 until=bag("Large Red Potion") < 40
    end

The `refill` block handles buying potions. The loop checks your red potion supply before each farming session and calls the block when fewer than 40 remain.

The farming session also ends when the red potion count drops below 40. The loop then checks again and refills if necessary.

The stop rule makes sure the run ends when the clock reaches 22:30.

### Reaching a kill target and tracking progress

If you have a specific number of kills in mind, you can use a variable and a `while` loop to track your progress.

    set goal = 1000
    while kills < goal
      farm map="Wolf Prairie" minutes=10
      say {kills} of {goal} kills, {arnebia_gained} arnebia so far
    end
    say goal reached
    hearthstone

The script keeps farming in 10-minute sessions until the kill count reaches 1,000.

After each session, it reports your current kill count and the amount of Arnebia gained. Once the target is reached, it announces that the goal has been reached and sends your character home.

### Targeting specific monsters in one area

You don't always need to farm an entire map. You can limit your farming area and choose exactly which monsters to target.

    farm map="central plains" area=180,150,240,210 only="boar" skip="Boar King" minutes=45

This sends your character to central plains and limits farming to the rectangle between the specified coordinates.

It only targets monsters whose names contain `boar`, while skipping `Boar King`. The session lasts for 45 minutes.

### Earning contribution before stopping

You can also set a target for contribution gained during a run.

    stop_when contribution_gained >= 5000 : 5000 contribution earned
    farm map="Orcus Tribe"

This starts farming in Orcus Tribe and keeps going until the run has gained at least 5,000 contribution.

Once the target is reached, the stop rule ends the run and displays the message in the log.

These examples are starting points. Feel free to change the maps, targets, times, and conditions to suit your own plans.


## 13. When something goes wrong

Even a small mistake can prevent a script from running correctly. Don't worry, though. Most scripting problems are easy to find once you know where to look.

Here are a few things to check when something doesn't work as expected.

### Check your script with F5

Press **F5** regularly while writing your script. This checks whether Uncle Farmer can understand the commands.

If something is wrong, the bot reports the line and describes the problem.

For example:

> line 4: farm: unknown option "minuts"

The cursor also jumps to the line with the problem, making it easier to find and fix the mistake.

In this example, `minuts` should be `minutes`.

### Finding text in a script

In the editor, **Ctrl+F** (or the **Find** button) asks for a text and goes to it from the cursor; **F3** goes to the next place and **Shift+F3** to the one before. The text found is selected and its line is said. Capital letters don't matter, and at the end of the script the search goes on from the top.

### Check that every block has an `end`

Commands such as `repeat`, `if`, `while`, `sub`, and `on_stop` open blocks.

Every block needs its own matching `end`. A missing `end` is one of the most common scripting mistakes.

For example:

    repeat
      farm minutes=30
      say farming session finished
    end

Make sure you don't accidentally leave out the final `end` when writing longer scripts.

### Put names with spaces in quotes

Map names, item names, and other names containing spaces must be wrapped in quotation marks.

Correct:

    travel "Wolf Prairie"

Incorrect:

    travel Wolf Prairie

Without quotation marks, the bot may not understand where the name begins or ends.

### Check the Log tab

The **Log** tab shows what the bot did, line by line. If a script behaves differently from what you expected, the log can help you see what happened.

The log is also saved in the `logs` folder, in your character's own log file (`logs/chars/...`), so you can check it later.

### Test your script safely

If you're trying out a new script or testing an unfamiliar command, it's a good idea to limit how long it can run.

Add this stop rule near the top:

    stop_when minutes >= 5 : test over

This ends the run after five minutes, giving you a chance to check whether everything works as expected.

### Turning a plan into a script

You don't always have to start from an empty editor.

If you already have a plan you like, open it in the plan editor and use **Save as script**.

Uncle Farmer converts the plan into script lines that you can then edit and customize.

With a little testing and the help of the Log tab, you'll be able to find and fix most scripting problems.


## Quick reference

Use this section when you need a quick reminder of a command or its syntax.

### Travel and movement

    travel <map> [at x,y]           walk to a map, optionally to a specific cell
    walk <x> <y>                    walk to a cell on the current map
    go <map> [at <x>,<y>]           use the walking assistant to reach a map
    go <map> at <x>,<y> to <npc>    reach a map and walk up to an NPC
    go dungeon <name>               walk up to a dungeon's entrance NPC
    go dungeon <name> talk          walk to the entrance and open its menu

### Farming

    farm [map=<map>|map=best] [minutes=<N>] [kills=<N>] [patrol=<kind>] [area=<x1>,<y1>,<x2>,<y2>]
         [points=<x,y;...>] [nogo=<x,y,radius;...>]
         [only=<names>] [skip=<names>] [elites=<fight|avoid>] [bosses=<seen|avoid>] [until=<condition>]
    triggers off                    this script does its own Before/After farming steps

### NPCs, shops and storage

    visit <kind>
    talk <npc>
    choose <text>
    buy <n> <item>
    sell <item> [n]
    withdraw <n> <item>
    deposit <item> [n]
    restock

### Tools and daily activities

    gem_maker [check]
    gem_breaker [check]
    enhance [check]
    chores [check] [only=...]
    bounties [check]
    construction_scan [publish=<kind>|auto=<kind>|then=<kind>] [lines=yes|no] [taken=yes|no] [highlands_first=yes|no]
                                    kind: announcement, broadcast or system, or several with commas and no
                                          space (publish=announcement,system), sent one after the other;
                                    auto: scan, then publish (a character without a gang elder's rights stops at once);
                                    then: the same, but such a character still scans and only publishing is left out;
                                    lines: an announcement with a line to each highland (default: Tools, Construction scanner)
                                    taken: also scan highlands taken from other gangs (default: Tools, Construction scanner)
                                    highlands_first: the report lists the highlands before the camps (same default)
    gather [check]
    lose_xp [check]                 each time the line runs: until the goal set in Tools, XP loser is met,
                                    or the amount set there is lost again (mode "lose")
    sell_collection [fish|ore|herb|all]
    buy_collection [check]
    potion_maker [check]
    craft_equipment [check]
    transfer give | transfer take
    survey [cities|all|everything|here|<map>] [brief]
    market scan|search|seller|buy ...   the Market searcher and buyer, as set in Tools, Market
    sell_shards
    clean_bag
    update_shard_prices
    store_items
    dungeon [check] [<cave>]        Spider cave, Scorpion Cave, Bottomless pit or White Bone Cave

### Signing in

    login [<character>]             select this saved character before the script runs (first line only)

### Following players

    follow <player> [role=heal|attack|both] [distance=N] [pull=N|off] [help=on|off] [skip="A, B"]
    come <player> [<map> [at x,y]]
    manage_team                     set the team up (Team tab), then manage it until the run is stopped

The `follow` options are this follow's own choices; any left out comes from the character's Team tab
(Following a leader):

- `role=heal` heals only: the character never attacks, not even what attacks it. `role=attack` never
  heals the team. `role=both` (the default) helps the fights and heals.
- `distance=N` keeps N tiles (1 to 30) from the player; a character that heals keeps within
  its heal's reach minus 1 tile.
- `pull=N` also attacks what comes within N tiles (1 to 30) of the player, before anyone hits it;
  `pull=off` waits until the team is fighting it.
- `help=off` fights only what attacks the character, not the team's fights.
- `skip="Bone Dragon, Lich"` never attacks these monsters, whatever they do.

For example, a healer soloing a dungeon with its tank:

    follow Tank role=heal distance=6 skip="Bone Dragon"

### Keys and healing

    keyboard_profile <name>
    key <key> [ms]
    hold <key> <s>
    wait <s>
    wait_until <condition> [timeout=<s>]
    wait_text <text> [from=game|chat|all] [timeout=<s>]
    read_menu <text>
    heal
    hearthstone
    use <item>
    read_item <name>

`wait_until` waits until the condition is true, looking twice a second, for at most the timeout (60
seconds unless you give one, a day at most); then `wait_met` is `true` if it came true, `false` if the
time ran out. Stop and Pause work while it waits; `stop_when` rules are looked at after it, as after
`wait`.

    wait_until hp_pct >= 90 timeout=120
    if not wait_met
      say still hurt after two minutes
    end

`wait_text` waits for a line of the game: see "Waiting for a line of the game" in section 6. `read_menu` reads
a line of the open menu: see "Reading a number from a menu" in section 10.

`read_item` reads a worn piece's description: see "Reading a worn piece" in section 6.

`use` uses an item from the bag, by its name (a potion, a scroll, a card); then `used` is `true` if it
went, `false` if the item isn't there or the game didn't take it, and the log says so.

`keyboard_profile` applies a named layout saved in **Tools → Keyboard Manager** for the character running the script: its own, its class's or everyone's (in that order when two have the same name). Quote names with spaces. The command applies saved slots, leaves omitted slots alone, and casts any selected preparation skills; what the character can't have (a skill not learned, an item, beast or pet it hasn't got) is left alone and named in the log. Place the command before the activity that needs the layout. Run it out of combat with game menus closed. A script is never changed when a profile it names is deleted: deleting the profile asks first and names the script, and the script then stops at that line with "Keyboard profile ... was not found" (Run, Disabled items lists it too). What the Triggers lists and the schedules name is disabled instead, not changed.

### Messages and values

    say <text>
    chat <room> <text>
    set <name> = <value>

`chat` writes a line on a chat channel of the game, with `{values}` worked out as in `say`. The room is
one of `team`, `gang`, `international`, `global`, `map`, `nearby` or `private` (the private channel you
joined). A line the game won't take (no international room joined, for instance) is said in the log
and the script goes on. The game takes any line for the team or the gang: with no team it goes nowhere,
and a character in no gang sends nothing to the gang. One room gets one line every 3 seconds at most (a
loop with no `wait` would send many a second, and the game may mute a character for that: the next line
waits its turn), and a line is cut to 300 characters.

    chat team {boss} on {map_name} at {x}, {y}

### Sounds

    sound_watch <ids>               set the game's watch filter: IDs/ranges, all, or off
    sound_mute <ids>                set the game's mute list, in place of the Sound Silencer's list
    sound_wait <ids> [timeout=<s>]  wait for a new matching sound request (30 seconds unless you give one)

`<ids>` are sound numbers (`7`), ranges (`1000-1010`), a list (`7,9-12`), `all` or `off`.

`sound_watch` sets the game's watch filter, the sounds the game reports to the bot. It stays as the script leaves it until it is changed or the game closes: the end of a script does not put it back.

`sound_mute` sets the game's mute list, in place of the Sound Silencer's saved list (the game has one list). It lasts to the end of the script that ran it, and then the Silencer's saved list is put back, however that script ended: finished, a stop rule, `stop`, the Stop key, an error, a lost connection or Uncle Farmer closing. After `on_stop`, when there is one. A `sub` is part of its script: a `sound_mute` inside one lasts to the end of the script, not of the `call`. If nothing is saved in the Silencer, or nothing is muted in it, the sounds the script muted play again. While the script holds the list, a Save in the Sound Silencer keeps your new list but does not apply it until that script ends, and the main window says so. A script that never uses `sound_mute` leaves the Silencer alone. So a script that does nothing but `sound_mute` changes nothing for long: put the line in the script that farms.

A saved script used as a Before or After farming step is a script like any other: its mute ends with the step, and the Silencer's saved list is back before the next step and before the farm that follows. A mute set by a Before step no longer covers the farm. To mute a whole run, by how the run starts:

- A script you write that farms: put `sound_mute` before the `farm` line, at the top of the script. If the script starts with `login` (a scheduled script does), `login` stays the first line and `sound_mute` comes right below it: `sound_mute` above `login` is refused.
- A plan: open it in the plan editor, use **Save as script**, add the `sound_mute` line to that script and run the script in place of the plan.
- Run, Autopilot with "One script of the day": the Before steps are lines of that one script and the After steps are in its `on_stop`, so a `sound_mute` in a step lasts to the end of the day's script. With the Triggers lists around the farming, the farming is one of your plans or a script Autopilot writes again each time it starts (`farm map=best`), so there is no script of yours to put the line in.
- Any of them: save the sounds you want muted in the Sound Silencer. Its list goes into every game when Uncle Farmer or the game starts, and stays until you change it.

A script that mutes for its whole run:

    sound_mute 1000-1010
    farm map=best

`sound_wait` waits for a new request for one of the sounds, at most the timeout (30 seconds unless you give one), and sets `sound_received`, `sound_id`, `sound_x`, `sound_y`, `sound_muted` and `sound_positioned`. It listens by its own connection and does not change the watch filter.

    sound_mute 1000-1010
    sound_wait 7 timeout=30
    if sound_received
      say heard sound {sound_id}
    end

### Stopping and ending a run

    stop_when <condition> [: message]
    stop [message]
    restart_game [max=<N>]
    on_stop ... end
    end_at start|safe|hearthstone|here|<map> [at x,y]
    keep_drop <minutes>
    keep_level <experience>

### Decisions and loops

    repeat [N] ... end
    while <condition> ... end
    break
    if ... elif ... else ... end

### Reusable blocks

    sub <name> ... end
    call <name>

