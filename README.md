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

Select an older recording and click **Convert and add to ARR**. Refresh
**A Realm Recorded (ARR)** to select and play the converted copy. Originals are kept.
Recordings already on the current version are hidden from the conversion list.

Supports FFXIV Windows build `2026.11.25.0000.0000`.

## CritLuck

CritLuck shows party hit counts, expected critical/direct-hit rates and luck
percentiles for level-100 PvE. Requires [ACT](https://advancedcombattracker.com/),
the [FFXIV ACT plugin](https://github.com/ravahn/FFXIV_ACT_Plugin), and
[OverlayPlugin](https://overlayplugin.github.io/OverlayPlugin/) on the same PC
as the game.

1. In **ACT > Plugins > OverlayPlugin > WSServer**, set the address to
   `127.0.0.1`, choose a port (`10501` by default), turn SSL off, and start the server.
2. Open `/critluck` > **Settings**, enter the same **Port**, and click **Apply**.
3. Enable **Level 100 PvE** for normal level-100 PvE combat. Outside combat,
   click **Fetch party stats** and wait for the ready count before pulling.

Fetching is unavailable during combat and stops when combat starts.
You can also examine party members yourself before pulling to save their stats.
Refresh party stats after gear changes. Click a player in **General** to see
attacks and individual hits. Around 50 is typical luck; higher is luckier.
**Hits counted / total** shows how many damage hits were used in the calculation.
Hover a dash to see why there is no score, including 0% chances and guaranteed outcomes.
The encounter selector opens the latest 30 fights. Scoring covers direct damage;
DoTs, pets and hits with missing stats or buff data are excluded.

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
