using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Jarvis Tray")]
[assembly: AssemblyProduct("Jarvis Desktop")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class JarvisTrayApp
{
    private static readonly HttpClient Http = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };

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

    private static void PostApi(string path)
    {
        try
        {
            var req = new HttpRequestMessage(HttpMethod.Post, "http://127.0.0.1:8000/api/jarvis" + path);
            string tok = ReadSessionToken();
            if (!string.IsNullOrEmpty(tok)) req.Headers.Add("X-Jarvis-Token", tok);
            req.Content = new StringContent("{}", Encoding.UTF8, "application/json");
            Http.SendAsync(req).GetAwaiter().GetResult();
        }
        catch
        {
            // ignore
        }
    }

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string rootDir = Path.GetFullPath(Path.Combine(baseDir, "..", ".."));
        string exePath = Path.Combine(rootDir, "JarvisDesktop.exe");

        var menu = new ContextMenuStrip();
        menu.Items.Add("開啟 Jarvis 全息指揮艙", null, (s, e) =>
        {
            if (File.Exists(exePath)) Process.Start(new ProcessStartInfo(exePath) { UseShellExecute = true });
        });
        menu.Items.Add("緊急停止 (Ctrl+Alt+Shift+J)", null, (s, e) => PostApi("/emergency-stop"));
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("結束並釋放 GPU VRAM", null, (s, e) =>
        {
            PostApi("/shutdown");
            Application.Exit();
        });

        var tray = new NotifyIcon
        {
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath),
            Text = "Jarvis 全息指揮艙",
            ContextMenuStrip = menu,
            Visible = true,
        };
        tray.DoubleClick += (s, e) =>
        {
            if (File.Exists(exePath)) Process.Start(new ProcessStartInfo(exePath) { UseShellExecute = true });
        };

        Application.Run();
        tray.Visible = false;
        tray.Dispose();
    }
}
