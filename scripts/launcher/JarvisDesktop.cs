using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

[assembly: AssemblyTitle("Jarvis Desktop")]
[assembly: AssemblyProduct("Jarvis Desktop")]
[assembly: AssemblyDescription("Jarvis 全息指揮艙桌面程式")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

internal static class JarvisDesktopLauncher
{
    [DllImport("shell32.dll", SetLastError = true)]
    private static extern int SetCurrentProcessExplicitAppUserModelID([MarshalAs(UnmanagedType.LPWStr)] string AppID);

    [STAThread]
    private static int Main(string[] args)
    {
        try { SetCurrentProcessExplicitAppUserModelID("OpenJarvis.JarvisDesktop"); } catch { }
        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string pyExe = Path.Combine(baseDir, ".venv", "Scripts", "pythonw.exe");
        if (!File.Exists(pyExe))
        {
            pyExe = Path.Combine(baseDir, ".venv", "Scripts", "python.exe");
        }
        if (!File.Exists(pyExe))
        {
            MessageBox.Show(
                "找不到 .venv\\Scripts\\pythonw.exe，請確認 OpenJarvis 虛擬環境完整。\n路徑：" + baseDir,
                "Jarvis Desktop",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }

        var argParts = new List<string> { "-m", "ultron.jarvis_desktop" };
        foreach (string a in args)
        {
            if (string.IsNullOrEmpty(a)) continue;
            if (a.IndexOfAny(new[] { ' ', '\t', '"' }) >= 0)
            {
                argParts.Add("\"" + a.Replace("\"", "\\\"") + "\"");
            }
            else
            {
                argParts.Add(a);
            }
        }

        var psi = new ProcessStartInfo
        {
            FileName = pyExe,
            Arguments = string.Join(" ", argParts),
            WorkingDirectory = baseDir,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        string srcDir = Path.Combine(baseDir, "src");
        string existingPyPath = Environment.GetEnvironmentVariable("PYTHONPATH") ?? "";
        psi.EnvironmentVariables["PYTHONPATH"] = string.IsNullOrWhiteSpace(existingPyPath)
            ? srcDir
            : srcDir + ";" + existingPyPath;

        try
        {
            Process.Start(psi);
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "啟動 Jarvis Desktop 失敗：\n" + ex.Message,
                "Jarvis Desktop",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }
    }
}
