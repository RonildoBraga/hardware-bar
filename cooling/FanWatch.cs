using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using LibreHardwareMonitor.Hardware;

namespace HardwareBar.Cooling;

// A per-session second instance of the monitor in watchdog-only mode. Its
// anonymous pipes carry heartbeats, never arbitrary paths, levels or IDs.
// If the CT dies the host restores. If the host dies the watch restores.
internal sealed class FanWatch : IDisposable
{
    private readonly Process _child;
    private readonly Task<string> _ready;
    private readonly long _start;
    private long _beat;

    internal FanWatch(long now)
    {
        _start = now;
        var info = new ProcessStartInfo(Process.GetCurrentProcess().MainModule.FileName, "--ct-case-watch")
        {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true
        };
        _child = Process.Start(info);
        _ready = _child.StandardOutput.ReadLineAsync();
    }

    internal bool Ready(long now)
    {
        if (_child.HasExited || (!_ready.IsCompleted && now - _start > 7000))
            throw new IOException("Watchdog unavailable");
        if (!_ready.IsCompleted) return false;
        if (_ready.Result != "ready" || (_beat != 0 && now - _beat > 2000))
            throw new IOException("Watchdog timeout");
        if (now - _beat >= 400 || _beat == 0)
        {
            _child.StandardInput.WriteLine(".");
            _beat = now;
        }
        return true;
    }

    public void Dispose()
    {
        // EOF also triggers verification of the restore on a normal exit.
        try { _child.StandardInput.Close(); } catch (IOException) { }
        _child.Dispose();
    }

    internal static int Run()
    {
        if (!Console.IsInputRedirected || !Console.IsOutputRedirected) return 1;
        var pc = new Computer { IsMotherboardEnabled = true };
        CasePort port = null;
        try
        {
            pc.Open();
            var candidate = new CasePort(pc, backup: true);
            if (!candidate.Chip.CaseAutomatic(save: true)) return 2;
            port = candidate;
            Console.WriteLine("ready");
            Console.Out.Flush();
            // A dedicated reader lets the watchdog time out even if the
            // parent process is frozen with the pipe still open.
            long beat = CtCooling.Now;
            var reader = new Thread(() =>
            {
                try
                {
                    while (Console.ReadLine() == ".")
                        Interlocked.Exchange(ref beat, CtCooling.Now);
                }
                catch (IOException) { }
                finally { Interlocked.Exchange(ref beat, -1); }
            }) { IsBackground = true };
            reader.Start();
            while (true)
            {
                long last = Interlocked.Read(ref beat);
                if (last < 0 || CtCooling.Now - last > 3000) break;
                Thread.Sleep(100);
            }
            return 0;
        }
        catch { return 3; }
        finally
        {
            if (port != null)
                for (int i = 0; i < 20; i++)
                {
                    try { if (port.Chip.CaseAutomatic(restore: true)) break; }
                    catch { }
                    Thread.Sleep(100);
                }
            pc.Close();
        }
    }
}
