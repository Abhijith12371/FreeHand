// Freehand's installer. With the program packed inside it is Freehand-Setup.exe; without it, it is uninstall.exe.
// It installs for the current user only, so Windows never asks for an administrator.
// For testing: /quiet /dir=C:\somewhere /noshortcuts /norun
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Freehand Setup")]
[assembly: AssemblyProduct("Freehand")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class Setup
{
    const string RegPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Freehand";
    const string List = "installed-files.txt";
    public static string Dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\Freehand");
    static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Freehand");
    static bool quiet, noShortcuts, noRun;

    static Stream Payload() { return Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"); }
    static string Link(Environment.SpecialFolder f) { return Path.Combine(Environment.GetFolderPath(f), "Freehand.lnk"); }

    [STAThread]
    static int Main(string[] args)
    {
        string remove = null;
        foreach (var a in args)
        {
            var l = a.ToLowerInvariant();
            if (l == "/quiet") quiet = true;
            else if (l == "/noshortcuts") noShortcuts = true;
            else if (l == "/norun") noRun = true;
            else if (l.StartsWith("/dir=")) Dir = Path.GetFullPath(a.Substring(5));
            else if (l.StartsWith("/remove=")) remove = Path.GetFullPath(a.Substring(8));
        }
        Application.EnableVisualStyles();
        try
        {
            if (remove != null) return Remove(remove);
            bool installer; using (var s = Payload()) installer = s != null;
            if (!installer) return AskToRemove();
            if (quiet) { Install(delegate { }); Finish(!noShortcuts, !noShortcuts, !noRun); return 0; }
            Application.Run(new Window());
            return 0;
        }
        catch (Exception e)
        {
            if (!quiet) MessageBox.Show(e.Message, "Freehand", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }
    }

    public static bool Running(string dir)
    {
        foreach (var p in Process.GetProcessesByName("Freehand"))
            try { if (p.MainModule.FileName.StartsWith(dir + "\\", StringComparison.OrdinalIgnoreCase)) return true; }
            catch (Exception) { }
        return false;
    }

    // Unpacks beside the old version first, so a failed update leaves the old one working.
    public static void Install(Action<int> progress)
    {
        if (Running(Dir)) throw new Exception("Freehand is open. Close it (right-click its icon near the clock and choose Quit), then try again.");
        if (Directory.Exists(Dir) && Directory.EnumerateFileSystemEntries(Dir).Any() && !File.Exists(Path.Combine(Dir, List)))
            throw new Exception("The folder " + Dir + " already has other files in it.");
        var fresh = Dir + ".new";
        if (Directory.Exists(fresh)) Directory.Delete(fresh, true);
        Directory.CreateDirectory(fresh);
        var names = new List<string>();
        try
        {
            using (var zip = new ZipArchive(Payload(), ZipArchiveMode.Read))
            {
                long total = zip.Entries.Sum(e => e.Length), done = 0;
                var free = new DriveInfo(Path.GetPathRoot(Dir)).AvailableFreeSpace;
                if (free < total + 100000000) throw new Exception("There isn’t enough free space. Freehand needs about " + (total / 1000000 + 100) + " MB.");
                foreach (var e in zip.Entries)
                {
                    if (e.Name == "") continue;
                    var to = Path.GetFullPath(Path.Combine(fresh, e.FullName));
                    if (!to.StartsWith(fresh + "\\", StringComparison.OrdinalIgnoreCase)) throw new Exception("This download is damaged.");
                    Directory.CreateDirectory(Path.GetDirectoryName(to));
                    e.ExtractToFile(to, true);
                    names.Add(to.Substring(fresh.Length + 1));
                    done += e.Length;
                    progress((int)(done * 100 / total));
                }
            }
            names.Add(List);
            File.WriteAllLines(Path.Combine(fresh, List), names);
            if (Directory.Exists(Dir)) Clear(Dir);
            if (Directory.Exists(Dir))  // the person keeps something of their own in there
                foreach (var n in names)
                {
                    var to = Path.Combine(Dir, n);
                    Directory.CreateDirectory(Path.GetDirectoryName(to));
                    File.Move(Path.Combine(fresh, n), to);
                }
            else MoveWithRetry(fresh, Dir);
        }
        finally { if (Directory.Exists(fresh)) try { Directory.Delete(fresh, true); } catch (IOException) { } catch (UnauthorizedAccessException) { } }
    }

    // A virus scanner can hold on to new files for a moment.
    static void MoveWithRetry(string from, string to)
    {
        for (int i = 0; ; i++)
            try { Directory.Move(from, to); return; }
            catch (IOException) { if (i == 20) throw; Thread.Sleep(500); }
            catch (UnauthorizedAccessException) { if (i == 20) throw; Thread.Sleep(500); }
    }

    // Deletes only what the installer put there.
    static void Clear(string dir)
    {
        var list = Path.Combine(dir, List);
        if (!File.Exists(list)) throw new Exception("Freehand isn’t installed in " + dir + ".");
        foreach (var n in File.ReadAllLines(list))
        {
            var f = Path.GetFullPath(Path.Combine(dir, n));
            if (n == List || !f.StartsWith(dir + "\\", StringComparison.OrdinalIgnoreCase)) continue;
            if (File.Exists(f)) { File.SetAttributes(f, FileAttributes.Normal); File.Delete(f); }
        }
        File.Delete(list);
        foreach (var d in Directory.GetDirectories(dir, "*", SearchOption.AllDirectories).OrderByDescending(d => d.Length))
            if (!Directory.EnumerateFileSystemEntries(d).Any()) Directory.Delete(d);
        if (!Directory.EnumerateFileSystemEntries(dir).Any()) Directory.Delete(dir);
    }

    public static void Finish(bool menu, bool desktop, bool run)
    {
        var exe = Path.Combine(Dir, "Freehand.exe");
        if (menu) Shortcut(Link(Environment.SpecialFolder.Programs), exe);
        if (desktop) Shortcut(Link(Environment.SpecialFolder.DesktopDirectory), exe);
        using (var k = Registry.CurrentUser.CreateSubKey(RegPath))
        {
            k.SetValue("DisplayName", "Freehand");
            k.SetValue("DisplayIcon", exe);
            k.SetValue("DisplayVersion", "1.0.0");
            k.SetValue("Publisher", "Freehand");
            k.SetValue("InstallLocation", Dir);
            k.SetValue("UninstallString", "\"" + Path.Combine(Dir, "uninstall.exe") + "\"");
            k.SetValue("EstimatedSize", (int)(new DirectoryInfo(Dir).EnumerateFiles("*", SearchOption.AllDirectories).Sum(f => f.Length) / 1024), RegistryValueKind.DWord);
            k.SetValue("NoModify", 1, RegistryValueKind.DWord);
            k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        if (run) Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = Dir });
    }

    static void Shortcut(string link, string exe)
    {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic l = shell.CreateShortcut(link);
        l.TargetPath = exe; l.WorkingDirectory = Path.GetDirectoryName(exe); l.Description = "Freehand"; l.Save();
    }

    // uninstall.exe can't delete itself while it runs, so a copy in the temporary folder does the work.
    static int AskToRemove()
    {
        var me = Application.ExecutablePath;
        var dir = Path.GetDirectoryName(me);
        if (!quiet && MessageBox.Show("Remove Freehand from this PC?", "Freehand", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return 0;
        var copy = Path.Combine(Path.GetTempPath(), "freehand-uninstall-" + Guid.NewGuid().ToString("N") + ".exe");
        File.Copy(me, copy);
        Process.Start(new ProcessStartInfo(copy, "\"/remove=" + dir + "\"" + (quiet ? " /quiet" : "")) { WorkingDirectory = Path.GetTempPath(), UseShellExecute = false });
        return 0;
    }

    static int Remove(string dir)
    {
        Thread.Sleep(800);
        if (Running(dir)) throw new Exception("Freehand is open. Close it (right-click its icon near the clock and choose Quit), then try again.");
        Clear(dir);
        string home = null;
        using (var k = Registry.CurrentUser.OpenSubKey(RegPath)) if (k != null) home = k.GetValue("InstallLocation") as string;
        if (string.Equals(home, dir, StringComparison.OrdinalIgnoreCase))
        {
            Registry.CurrentUser.DeleteSubKeyTree(RegPath, false);
            foreach (var f in new[] { Environment.SpecialFolder.Programs, Environment.SpecialFolder.DesktopDirectory })
                if (File.Exists(Link(f))) File.Delete(Link(f));
        }
        var cache = Path.Combine(Data, "cache");  // drawing files that Freehand makes again when needed
        if (Directory.Exists(cache)) Directory.Delete(cache, true);
        if (quiet) return 0;
        if (Directory.Exists(Data) && MessageBox.Show("Freehand has been removed.\n\nDelete its settings too, including anything you wrote under About you?", "Freehand", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes)
            foreach (var n in new[] { "settings.json", "freehand.log", "freehand.ico", "mic-test.txt" })
                if (File.Exists(Path.Combine(Data, n))) File.Delete(Path.Combine(Data, n));
        if (Directory.Exists(Data) && !Directory.EnumerateFileSystemEntries(Data).Any()) Directory.Delete(Data);
        MessageBox.Show("Done. Any keys you saved are still in Windows, under Credential Manager, where you can remove them.", "Freehand");
        return 0;
    }
}

class Window : Form
{
    static readonly Color Ground = Color.FromArgb(12, 13, 27), Ink = Color.FromArgb(243, 243, 251), Soft = Color.FromArgb(179, 181, 210), Lilac = Color.FromArgb(191, 176, 255);
    readonly Label title, text;
    readonly CheckBox desktop;
    readonly Button go;
    readonly Panel track, fill;
    bool busy, done;

    public Window()
    {
        AutoScaleDimensions = new SizeF(96, 96); AutoScaleMode = AutoScaleMode.Dpi;
        Text = "Install Freehand"; ClientSize = new Size(520, 330); BackColor = Ground; ForeColor = Ink;
        FormBorderStyle = FormBorderStyle.FixedSingle; MaximizeBox = false; StartPosition = FormStartPosition.CenterScreen;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); Font = new Font("Segoe UI", 11);
        var picture = new PictureBox { Bounds = new Rectangle(36, 30, 56, 56), SizeMode = PictureBoxSizeMode.Zoom, Image = new Icon(Icon, 256, 256).ToBitmap() };
        title = new Label { Bounds = new Rectangle(104, 32, 390, 52), Font = new Font("Segoe UI", 22), Text = "Install Freehand", TextAlign = ContentAlignment.MiddleLeft };
        text = new Label { Bounds = new Rectangle(36, 106, 450, 76), ForeColor = Soft, Text = "Talk or type to your PC and watch it work.\nFreehand is installed for you only and needs about " + SizeNeeded() + " MB." };
        desktop = new CheckBox { Bounds = new Rectangle(38, 186, 440, 30), Checked = true, Text = "Put an icon on the desktop" };
        track = new Panel { Bounds = new Rectangle(36, 200, 448, 6), BackColor = Color.FromArgb(45, 44, 92), Visible = false };
        fill = new Panel { Bounds = new Rectangle(0, 0, 0, 6), BackColor = Lilac };
        track.Controls.Add(fill);
        go = new Button { Bounds = new Rectangle(36, 246, 448, 50), Text = "Install", BackColor = Lilac, ForeColor = Color.FromArgb(14, 11, 38), FlatStyle = FlatStyle.Flat, Font = new Font("Segoe UI Semibold", 12), Cursor = Cursors.Hand };
        go.FlatAppearance.BorderSize = 0;
        go.Click += delegate { if (done) Open(); else Start(); };
        Controls.AddRange(new Control[] { picture, title, text, desktop, track, go });
        AcceptButton = go;
        FormClosing += delegate(object s, FormClosingEventArgs e) { if (busy) e.Cancel = true; };
    }

    static long SizeNeeded()
    {
        using (var z = new ZipArchive(Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))) return z.Entries.Sum(e => e.Length) / 1000000;
    }

    void Start()
    {
        busy = true; go.Enabled = false; go.Text = "Installing"; desktop.Visible = false; track.Visible = true;
        text.Text = "This takes about a minute.";
        bool icon = desktop.Checked;
        new Thread(() =>
        {
            Exception wrong = null;
            int shown = -1;
            try
            {
                Setup.Install(p => { if (p != shown) { shown = p; BeginInvoke((Action)(() => fill.Width = track.Width * p / 100)); } });
            }
            catch (Exception e) { wrong = e; }
            BeginInvoke((Action)(() =>
            {
                busy = false; go.Enabled = true; track.Visible = false;
                if (wrong == null) try { Setup.Finish(true, icon, false); } catch (Exception e) { wrong = e; }
                if (wrong != null) { title.Text = "Not installed"; text.Text = wrong.Message; go.Text = "Try again"; desktop.Visible = true; return; }
                done = true; title.Text = "Freehand is ready"; go.Text = "Open Freehand";
                text.Text = "You’ll find it in the Start menu. In Freehand, open Brain to choose an AI. Free online needs no account.";
            }));
        }) { IsBackground = true }.Start();
    }

    void Open()
    {
        Process.Start(new ProcessStartInfo(Path.Combine(Setup.Dir, "Freehand.exe")) { WorkingDirectory = Setup.Dir });
        Close();
    }
}
