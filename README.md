# Dalamud Plugins

Add this URL under **Custom Plugin Repositories** in `/xlsettings`:

```text
https://raw.githubusercontent.com/renasagi/dalamud-plugins/main/pluginmaster.json
```

Open `/xlplugins` to browse and install the plugins.

| Plugin | What it does | Command |
| --- | --- | --- |
| CritLuck | Shows party hit counts, expected rates and luck percentiles. | `/critluck` |
| InfoBar | Hides and restores selected Server Info Bar entries. | `/infobar` |
| Client Language Override | Selects the client language reported to other players. | `/clientlang` |
| Party Initials | Changes party-list and chat name formats. | `/pli` |

## CritLuck

CritLuck shows party hit counts, expected critical/direct-hit rates and luck
percentiles. Requires [IINACT](https://github.com/marzent/IINACT).
Add IINACT's repository under **Custom Plugin Repositories** in `/xlsettings`:

```text
https://raw.githubusercontent.com/marzent/IINACT/main/repo.json
```

Install **IINACT** and **CritLuck** from `/xlplugins`, then open `/critluck`.
Click a player row for details. Use **Clear** between encounters.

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
