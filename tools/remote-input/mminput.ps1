# Testing only: performs input and screenshots in the signed-in desktop session, for driving a second test computer
# over SSH (an SSH session cannot see or touch the desktop). Run through a scheduled task that runs "only when the user is
# logged on" (scripts/remote-input.py sets it up). Reads commands, one per line, from cmd.txt next to this file:
#   click X Y | rclick X Y | move X Y | key NAME [HOLD_MS] | down NAME | up NAME | type TEXT | wait MS | shot FILE | focus TITLE
# X Y are pixels of the game window's client area (the shot's pixels). Writes done.txt (or error.txt) when finished.
$ErrorActionPreference = 'Stop'
$dir = $PSScriptRoot
Add-Type -ReferencedAssemblies System.Drawing, System.Windows.Forms @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;
public static class MMIn {
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
    [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint f, UIntPtr e);
    [DllImport("user32.dll")] public static extern uint MapVirtualKey(uint code, uint type);
    [DllImport("user32.dll")] public static extern short VkKeyScan(char ch);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
    public static void Key(byte vk, bool down) {
        byte scan = (byte)MapVirtualKey(vk, 0);
        uint ext = (vk >= 0x21 && vk <= 0x2E) ? 1u : 0u;
        keybd_event(vk, scan, (down ? 0u : 2u) | ext, UIntPtr.Zero);
    }
    // One character with this keyboard's layout (on AZERTY the digits need Shift), so text fields get what was asked.
    public static void Char(char ch) {
        short r = VkKeyScan(ch);
        if (r == -1) return;
        byte vk = (byte)(r & 0xFF);
        int mods = (r >> 8) & 0xFF;
        if ((mods & 1) != 0) Key(0x10, true);
        if ((mods & 2) != 0) Key(0x11, true);
        if ((mods & 4) != 0) Key(0x12, true);
        Key(vk, true); Key(vk, false);
        if ((mods & 4) != 0) Key(0x12, false);
        if ((mods & 2) != 0) Key(0x11, false);
        if ((mods & 1) != 0) Key(0x10, false);
    }
    public static Rectangle Client(IntPtr h) {
        RECT r; GetClientRect(h, out r); POINT p = new POINT(); ClientToScreen(h, ref p);
        return new Rectangle(p.X, p.Y, r.R - r.L, r.B - r.T);
    }
    public static void Shot(Rectangle r, string file) {
        using (var b = new Bitmap(r.Width, r.Height)) {
            using (var g = Graphics.FromImage(b)) g.CopyFromScreen(r.Location, Point.Empty, r.Size);
            b.Save(file, System.Drawing.Imaging.ImageFormat.Png);
        }
    }
}
'@
[MMIn]::SetProcessDPIAware() | Out-Null
$vk = @{ enter = 0x0D; return = 0x0D; esc = 0x1B; escape = 0x1B; space = 0x20; tab = 0x09; back = 0x08; left = 0x25; up = 0x26;
    right = 0x27; down = 0x28; shift = 0x10; ctrl = 0x11; alt = 0x12; f1 = 0x70; f2 = 0x71; f3 = 0x72; f4 = 0x73; f5 = 0x74;
    f6 = 0x75; f7 = 0x76; f8 = 0x77; f9 = 0x78; f10 = 0x79; f11 = 0x7A; f12 = 0x7B; delete = 0x2E }
function Get-VK([string]$name) {
    $n = $name.ToLower()
    if ($vk.ContainsKey($n)) { return [byte]$vk[$n] }
    if ($n.Length -eq 1) { return [byte][char]$n.ToUpper() }
    throw "unknown key $name"
}
function Get-Game {
    $p = Get-Process FieldsOfMistria -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    if (-not $p) { throw 'game window not found' }
    return $p.MainWindowHandle
}
Remove-Item "$dir\done.txt", "$dir\error.txt" -ErrorAction SilentlyContinue
try {
    $h = $null
    foreach ($line in Get-Content "$dir\cmd.txt") {
        $a = $line.Trim() -split '\s+', 2
        $op = $a[0]; $rest = if ($a.Count -gt 1) { $a[1] } else { '' }
        if (-not $op) { continue }
        if ($op -in 'click', 'rclick', 'move', 'shot', 'focus' -and -not $h) { $h = Get-Game }
        switch ($op) {
            'focus' { [MMIn]::ShowWindow($h, 9) | Out-Null; [MMIn]::SetForegroundWindow($h) | Out-Null; Start-Sleep -Milliseconds 200 }
            { $_ -in 'click', 'rclick', 'move' } {
                $xy = $rest -split '\s+'; $c = [MMIn]::Client($h)
                [MMIn]::SetCursorPos($c.X + [int]$xy[0], $c.Y + [int]$xy[1]) | Out-Null; Start-Sleep -Milliseconds 60
                if ($op -eq 'click') { [MMIn]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 60; [MMIn]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero) }
                if ($op -eq 'rclick') { [MMIn]::mouse_event(8, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 60; [MMIn]::mouse_event(16, 0, 0, 0, [UIntPtr]::Zero) }
            }
            'key' {
                $k = $rest -split '\s+'; $hold = if ($k.Count -gt 1) { [int]$k[1] } else { 80 }
                $mods = @(); $parts = $k[0] -split '\+'
                foreach ($m in $parts[0..($parts.Count - 2)]) { if ($parts.Count -gt 1) { $mods += Get-VK $m } }
                $main = Get-VK $parts[-1]
                foreach ($m in $mods) { [MMIn]::Key($m, $true) }
                [MMIn]::Key($main, $true); Start-Sleep -Milliseconds $hold; [MMIn]::Key($main, $false)
                foreach ($m in $mods) { [MMIn]::Key($m, $false) }
            }
            'down' { [MMIn]::Key((Get-VK $rest), $true) }
            'up' { [MMIn]::Key((Get-VK $rest), $false) }
            'type' { foreach ($ch in $rest.ToCharArray()) { [MMIn]::Char($ch); Start-Sleep -Milliseconds 30 } }
            'wait' { Start-Sleep -Milliseconds ([int]$rest) }
            'shot' { [MMIn]::Shot([MMIn]::Client($h), $(if ($rest) { $rest } else { "$dir\shot.png" })) }
            default { throw "unknown op $op" }
        }
    }
    Set-Content "$dir\done.txt" 'ok'
} catch {
    Set-Content "$dir\error.txt" $_.ToString()
}
