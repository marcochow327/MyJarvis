using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("MyJarvis Tray")]
[assembly: AssemblyProduct("MyJarvis")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class MyJarvisTrayApp
{
    private static readonly HttpClient Http = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
    private static bool _ttsMuted = false;

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool DestroyIcon(IntPtr hIcon);

    private static string ReadSessionToken()
    {
        try
        {
            string p = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                ".openjarvis",
                "session.token"
            );
            return File.Exists(p) ? File.ReadAllText(p, Encoding.UTF8).Trim() : "";
        }
        catch
        {
            return "";
        }
    }

    private static void PostApi(string path, string jsonBody = "{}")
    {
        try
        {
            var req = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8000/api/jarvis" + path);
            string tok = ReadSessionToken();
            if (!string.IsNullOrEmpty(tok)) req.Headers.Add("X-Jarvis-Token", tok);
            req.Content = new StringContent(jsonBody, Encoding.UTF8, "application/json");
            Http.SendAsync(req).GetAwaiter().GetResult();
        }
        catch
        {
            // ignore
        }
    }

    private static Icon CreateStatusIcon(Icon baseIcon, bool online)
    {
        using (var bmp = new Bitmap(32, 32))
        using (var g = Graphics.FromImage(bmp))
        {
            g.DrawIcon(baseIcon, new Rectangle(0, 0, 32, 32));
            using (var brush = new SolidBrush(online ? Color.FromArgb(52, 211, 153) : Color.FromArgb(244, 63, 94)))
            using (var pen = new Pen(Color.Black, 1.5f))
            {
                g.FillEllipse(brush, 20, 20, 10, 10);
                g.DrawEllipse(pen, 20, 20, 10, 10);
            }
            IntPtr hIcon = bmp.GetHicon();
            try
            {
                using (var temp = Icon.FromHandle(hIcon))
                {
                    return (Icon)temp.Clone();
                }
            }
            finally
            {
                DestroyIcon(hIcon);
            }
        }
    }

    [STAThread]
    private static void Main()
    {
        bool createdNew;
        using (var mutex = new Mutex(true, @"Local\MyJarvisTraySingleInstance", out createdNew))
        {
            if (!createdNew)
            {
                return;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string rootDir = Path.GetFullPath(Path.Combine(baseDir, "..", ".."));
            string exePath = Path.Combine(rootDir, "MyJarvis.exe");

            Icon baseIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath) ?? SystemIcons.Application;
            Icon onlineIcon = CreateStatusIcon(baseIcon, true);
            Icon offlineIcon = CreateStatusIcon(baseIcon, false);

            var muteItem = new ToolStripMenuItem("靜音語音朗讀");
            muteItem.Click += (s, e) =>
            {
                _ttsMuted = !_ttsMuted;
                muteItem.Checked = _ttsMuted;
                PostApi("/preferences", _ttsMuted ? "{\"tts_muted\":true}" : "{\"tts_muted\":false}");
            };

            var menu = new ContextMenuStrip();
            menu.Items.Add("開啟 MyJarvis", null, (s, e) =>
            {
                if (File.Exists(exePath)) Process.Start(new ProcessStartInfo(exePath) { UseShellExecute = true });
            });
            menu.Items.Add(muteItem);
            menu.Items.Add("緊急停止 (Ctrl+Alt+Shift+J)", null, (s, e) => PostApi("/emergency-stop"));
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("結束並釋放 GPU VRAM", null, (s, e) =>
            {
                PostApi("/shutdown");
                Application.Exit();
            });

            var tray = new NotifyIcon
            {
                Icon = offlineIcon,
                Text = "MyJarvis — 檢查中...",
                ContextMenuStrip = menu,
                Visible = true,
            };
            tray.DoubleClick += (s, e) =>
            {
                if (File.Exists(exePath)) Process.Start(new ProcessStartInfo(exePath) { UseShellExecute = true });
            };

            bool lastOnline = false;
            var timer = new System.Windows.Forms.Timer { Interval = 5000 };
            timer.Tick += async (s, e) =>
            {
                bool online = false;
                try
                {
                    var resp = await Task.Run(() => Http.GetAsync("http://127.0.0.1:8000/api/jarvis/ping"));
                    online = resp.IsSuccessStatusCode;
                }
                catch
                {
                    online = false;
                }
                if (online != lastOnline)
                {
                    lastOnline = online;
                    tray.Icon = online ? onlineIcon : offlineIcon;
                    tray.Text = online ? "MyJarvis — 運行中" : "MyJarvis — 離線";
                }
            };
            timer.Start();

            Application.Run();
            timer.Stop();
            timer.Dispose();
            tray.Visible = false;
            tray.Dispose();
            onlineIcon.Dispose();
            offlineIcon.Dispose();
        }
    }
}
