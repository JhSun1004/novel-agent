// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Launcher
{
    [STAThread]
    static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--self-test";
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string exe = Path.Combine(root, "runtime", "pythonw.exe");
            string module = check ? "tools.portable_check" : "novel_agent.launcher";
            var config = new ProcessStartInfo(exe, "-I -B -S -X utf8 -m " + module);
            config.WorkingDirectory = root;
            config.UseShellExecute = false;
            config.CreateNoWindow = true;
            config.EnvironmentVariables.Remove("TCL_LIBRARY");
            config.EnvironmentVariables.Remove("TK_LIBRARY");
            config.EnvironmentVariables.Remove("TCLLIBPATH");
            using (Process process = Process.Start(config))
            {
                process.WaitForExit();
                if (check || process.ExitCode == 0) return process.ExitCode;
            }
        }
        catch (Exception)
        {
            if (check) return 1;
        }
        MessageBox.Show("启动失败。请完整解压 Windows 版，保留 runtime 文件夹，在启动工作台.cmd 中查看详细信息。",
                        "Novel Agent", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return 1;
    }
}
