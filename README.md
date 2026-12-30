# MistriaMulti

⚠ AI WAS USED IN DEVELOPMENT OF THIS MOD

This is a Fields of Mistria multiplayer port I made for my friends and I, since the other ones I tried were not adequate.

## Install (Windows, every player)

1. Download `MistriaMulti-<version>-Windows.zip` from [Releases](https://github.com/tomrocksyou/MistriaMulti/releases/latest). Right-click it > **Extract All**, into a folder you will keep.
2. Close the game. Open the `MistriaMulti` folder in there and double-click `Install-Mod.bat`.
3. Download and open [MOMI](https://github.com/Garethp/Mods-of-Mistria-Installer/releases/latest/download/ModsOfMistriaInstaller.exe). Check that **MistriaMulti** is ticked and click **Install**.

## Play with Steam friends

1. Start the game from Steam and click **Multiplayer**.
2. Host: **Host a game** > **Start hosting** > **Invite** your friends > **Start playing**, then pick your world.
3. Friends: accept the invite in Steam. Or click **Multiplayer** > **Join a game** and pick the name with **(Steam)** after it.

Everyone needs the mod, in the same version. Without it, the game closes when you accept an invite. Your singleplayer saves are not changed.

## Something doesn't work?

<details>
<summary><b>No Multiplayer button, or it says offline</b></summary>

- Did the game just update? Open MOMI and click **Install** again.
- It says the mod needs an update? See **Update** below.
- Did you move the MistriaMulti folder? Double-click `Install-Mod.bat` again.
- Still offline? Open `MistriMulti.exe` and click **Steam setup...** It copies a line. In Steam, right-click Fields of Mistria > Properties > General > Launch Options and paste it there.

</details>

<details>
<summary><b>My friend is not in the list</b></summary>

- Are you friends on Steam, both online, and is your friend hosting? Click **Refresh**, or ask for an invite.
- New world? Friends can join once the game says it is saved.
- Did Windows ask about `mistrimulti-helper`? Click **Allow**. Clicked Cancel? Open Windows Security > Firewall & network protection > Allow an app through firewall > **Change settings**, and tick `mistrimulti-helper`.
- Still nothing? Use Tailscale, below.

</details>

<details>
<summary><b>Play without Steam: Tailscale</b></summary>

1. Everyone installs [Tailscale](https://tailscale.com/download) (free) and logs in.
2. The host opens the [machines page](https://login.tailscale.com/admin/machines), clicks **...** next to their computer, then **Share**, and sends each friend a link.
3. Each friend opens the link and accepts with their own account.
4. The host starts hosting. The game shows an address that starts with `100.`
5. Friends: **Multiplayer** > **Join a game** > **Type an address**, and type it.

</details>

<details>
<summary><b>Windows says "protected your PC"</b></summary>

Click **More info** > **Run anyway**.

</details>

<details>
<summary><b>Update</b></summary>

- **Windows:** close the game, open `MistriMulti.exe`, click **Update MistriMulti**, then **Install** in MOMI again.
- **Windows, from 0.4.9 or older:** do the install steps again with the new zip. Then empty the Launch Options box in Steam (right-click Fields of Mistria > Properties > General).
- **Linux:** close the game, run `./install.sh --update`, then **Install** in MOMI again.

</details>

<details>
<summary><b>Remove the mod</b></summary>

1. Close the game. In MOMI, untick **MistriaMulti** and click **Install**.
2. **Windows:** in the game folder, delete `mistrimulti-folder.txt` and `version.dll`. No `mistrimulti-folder.txt` there? Then leave `version.dll` alone.
3. **Linux:** close Steam and run `./install.sh --uninstall`.
4. Did you paste a line into Launch Options in Steam? Empty that box.
5. Delete the MistriaMulti folder.

</details>

<details>
<summary><b>Linux / Steam Deck</b></summary>

1. On Steam Deck, switch to Desktop Mode. Close Steam.
2. Download `MistriaMulti-<version>-Linux.tar.gz` from [Releases](https://github.com/tomrocksyou/MistriaMulti/releases/latest) and unpack it.
3. Open a terminal in the `MistriaMulti` folder and run `./install.sh`.
4. Get `ModsOfMistriaInstaller-linux` from [MOMI](https://github.com/Garethp/Mods-of-Mistria-Installer/releases/latest), allow it to run (Properties > Permissions) and open it. Check that **MistriaMulti** is ticked and click **Install**.
5. To play with friends, use Tailscale (above). Playing through Steam friends only works on Windows for now.

- Steam was still open? Close it and run `./install.sh` again.
- Found a bug? Send me `launcher.log` and `helper.log` from the game's `mod_data/mistrimulti` folder.

</details>

<details>
<summary><b>Found a bug</b></summary>

Open `MistriMulti.exe`, click **Collect Logs** right after it happens, and send me that folder with what you were doing.

</details>

Works with game version 1.0.6, 1.0.8 and 1.0.9.

## License

GNU GPL version 3, see `LICENSE`.
