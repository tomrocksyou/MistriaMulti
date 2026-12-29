# MistriaMulti

⚠ AI WAS USED IN DEVELOPMENT OF THIS MOD

This is a Fields of Mistria multiplayer port I made for my friends and I, since the other ones I tried were not adequate.

## 1. Install (every player)

You need Fields of Mistria on Steam (1.0.6, 1.0.8 or 1.0.9) and [MOMI](https://github.com/Garethp/Mods-of-Mistria-Installer/releases) 0.19 or later, the mod installer.

**Windows**

1. Download `MistriaMulti-<version>-Windows.zip` from [Releases](https://github.com/tomrocksyou/MistriaMulti/releases/latest).
2. Unzip it somewhere you will keep it. Don't move the folder afterwards.
3. Close the game and double-click `Install-Mod.bat`.
4. Open MOMI, tick **MistriaMulti**, click **Install**.
5. Open `MistriMulti.exe` and click **Steam setup...** It copies a line.
6. In Steam: right-click Fields of Mistria > Properties > General > Launch Options. Paste the line there.

**Linux / Steam Deck (Desktop Mode)**

1. Download `MistriaMulti-<version>-Linux.tar.gz` from [Releases](https://github.com/tomrocksyou/MistriaMulti/releases/latest) and unpack it.
2. Close Steam, open a terminal in that folder and run `./install.sh`.
3. Open MOMI, tick **MistriaMulti**, click **Install**.

## 2. Set up Tailscale (only without Steam friends)

Skip this if you are all friends on Steam and play on Windows, or if everyone is on the same home network.

**Everyone**

1. Install [Tailscale](https://tailscale.com/download). It is free.
2. Open it and log in, for example with Google.
3. Check that it says **Connected**.

**The host**

1. Open the [Tailscale machines page](https://login.tailscale.com/admin/machines).
2. Find your computer in the list, click the **...** next to it, then **Share**.
3. Make a share link for each friend and send it to them.

**Each friend**

1. Open the link the host sent you.
2. Log in with your own Tailscale account and accept.

## 3. Play

**Host**

1. Start the game from Steam.
2. Click **Multiplayer** > **Host a game** > **Start hosting**.
3. Steam friends can join now. Anyone else needs the address that starts with `100.`
4. Click **Start playing**, then pick your world or make a new one.

**Join**

1. Start the game from Steam.
2. Click **Multiplayer** > **Join a game**.
3. Pick your friend from the list. Steam friends have **(Steam)** after their name. Not in the list? Click **Type an address** and type the host's `100.` address.
4. Make your character.

A second window shows what is sent and received through Steam. Press **M** in it to see more detail.

Friends get the world as it was last saved, so the host should sleep once before friends join an older world.

Your singleplayer saves are separate and are not changed.

## 4. Update

Everyone needs the same version.

- **Windows:** close the game, open `MistriMulti.exe`, click **Update MistriMulti**, then click **Install** in MOMI again.
- **Linux:** close the game, run `./install.sh --update`, then click **Install** in MOMI again.

## If it doesn't work

- **Multiplayer says offline:** do the Steam launch option step again.
- **A Steam friend is not in the list:** check that you are friends on Steam, that Steam is online for both of you, and that they are hosting. Then click **Refresh**.
- **A friend can't find the host with Tailscale:** check that Tailscale says Connected for both of you, then type the `100.` address by hand.
- **Windows asks about `mistrimulti-helper.exe`:** click Allow. If you clicked Cancel, open Windows Security > Firewall & network protection > Allow an app through firewall, and tick `mistrimulti-helper`.
- **Found a bug:** open `MistriMulti.exe`, click **Collect Logs** right after it happens, and send me that folder with what you were doing.

## License

GNU GPL version 3, see `LICENSE`.
