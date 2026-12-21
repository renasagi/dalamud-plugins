# Dalamud Plugins

## Installation

1. In game, type `/xlsettings` and open the **Experimental** tab.
2. Scroll to **Custom Plugin Repositories** and paste this URL into the empty URL field:

   ```text
   https://raw.githubusercontent.com/renasagi/dalamud-plugins/main/pluginmaster.json
   ```

3. Click **+**, leave the repository enabled, then click **Save and Close**.
4. Type `/xlplugins`, open **All Plugins**, search for a plugin below, and click **Install**.

## Plugins

| Plugin | What it does | Command |
| --- | --- | --- |
| CritLuck | Shows party hit counts, expected rates and luck percentiles. | `/critluck` |
| InfoBar | Hides and restores selected Server Info Bar entries. | `/infobar` |
| Client Language Override | Selects the client language reported to other players. | `/clientlang` |
| Party Initials | Changes party-list and chat name formats. | `/pli` |
| Reprise | Converts supported older Duty Recorder recordings. | `/reprise` |

## Reprise

Reprise opens to the left of Duty Recorder, or with `/reprise`. Search by duty
or recording name, sort by date or name, and double-click a recording to rename it.

Choose **Convert**, select an older recording and click **Convert and add to ARR**. Refresh
**A Realm Recorded (ARR)** to select and play the converted copy. Originals are kept.
Recordings already on the current version are hidden from the conversion list.

Use **Include other folders** to search outside ARR's folders. To save one
attempt, choose **Anonymize**, set **Range** to **Last pull** or enter a pull
number, then click **Anonymize and add to ARR**.

Supports FFXIV Windows build `2026.11.25.0000.0000`.

## CritLuck

CritLuck scores critical-hit and direct-hit luck from level 1 to 100, including
in synced duties. Supported pet attacks count toward their owner's score.

You need [ACT](https://advancedcombattracker.com/), the
[FFXIV ACT plugin](https://github.com/ravahn/FFXIV_ACT_Plugin), and
[OverlayPlugin](https://overlayplugin.github.io/OverlayPlugin/) on the same PC
as the game.

1. In **ACT > Plugins > OverlayPlugin > WSServer**, set the address to
   `127.0.0.1`, choose a port (`10501` by default), turn SSL off, and start the server.
2. Open `/critluck` > **Settings**, enter the same **Port**, and click **Apply**.
3. Enable **PvE scoring**. Before pulling, click **Fetch party stats** or
   examine party members yourself.

Fetching stops when combat starts. Refresh party stats after gear or food
changes and when food wears off.

Click a player in **General** to see attacks and individual hits. A score
around 50 is typical. Higher scores mean better luck. **Hits counted / total**
shows how many hits went into the score. Hover a dash to see why a score is
unavailable. The encounter selector keeps the latest 30 fights.

CritLuck skips damage over time and hits with missing stats or buff data.

## InfoBar

Select entries with `/infobar`, then use `/infobar toggle` to hide or restore
the group. `/infobar list` shows available names and aliases. Close Dalamud
Settings before changing visibility or unloading the plugin.

## Client Language Override

Choose Japanese, English, German or French with `/clientlang`.
`/clientlang off` restores your original reported language. Supports FFXIV
Windows build `2026.11.25.0000.0000`.

## Party Initials

Use `/pli` for initials, `/pli full` for full names, `/pli forename` for
`Forename S.`, or `/pli surname` for `F. Surname`.

Party Initials is deprecated. [Vanilla+](https://github.com/MidoriKami/VanillaPlus)
provides these controls through **Game Config Command**. Enable that feature and
run these commands outside combat for initials:

```text
/gameconfig control PartyListNameType 3
/gameconfig ui LogNameType 3
```

Use `0` for full names, `1` for `Forename S.`, `2` for `F. Surname`, or `3` for
`F. S.`. Use the same value in both commands.
