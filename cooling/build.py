"""Build the Windows monitoring host in an isolated directory, without installing it.

Requires git and the .NET 10 SDK. Pin the source and fail on an unexpected hook.
The upstream source and modifications to its files remain subject to MPL 2.0.
"""
from pathlib import Path
import shutil
import subprocess
import sys

BASE = "3d331e3370efb858411f19511373eff65a218701"
ORIGIN = "https://github.com/LibreHardwareMonitor/LibreHardwareMonitor.git"
HERE = Path(__file__).resolve().parent
HOST = "HardwareBar.Cooling.CtCooling"


def prepare(source: Path):
    def original(relative):
        data = subprocess.check_output(["git", "-C", source, "show", f"{BASE}:{relative}"])
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252")  # Some original source headers use Windows encoding.

    def edit(relative, *changes):
        text = original(relative)
        for before, after in changes:
            if text.count(before) != 1:
                raise ValueError(f"Unexpected source in {relative}: {before}")
            text = text.replace(before, after)
        (source / relative).write_text(text, encoding="utf-8", newline="\n")

    hw = "LibreHardwareMonitorLib/Hardware/"
    app = "LibreHardwareMonitor/"
    for name in ("CasePort", "FanWatch", "FanPolicy", "CtCooling", "CoolingScan"):
        shutil.copyfile(HERE / f"{name}.cs", source / "LibreHardwareMonitorLib" / f"{name}.cs")

    # PR #2549. The CT's temporary level and mode must never be saved or
    # replayed at sign-in, even if Windows logs off during an active session.
    channel = 'Sensor.Identifier.ToString() != HardwareBar.Cooling.CasePort.Channel'
    edit(hw+"Control.cs",
         ("ControlMode = ControlMode.Software;\n        SoftwareValue = value;",
          "SoftwareValue = value;\n        ControlMode = ControlMode.Software;"),
         ("_mode = (ControlMode)mode;", f"_mode = {channel} ? (ControlMode)mode : ControlMode.Undefined;"),
         *[(f'_settings.SetValue(new Identifier(Identifier, "{key}")',
            f'if ({channel}) _settings.SetValue(new Identifier(Identifier, "{key}")')
           for key in ("mode", "value")])
    edit(hw+"Sensor.cs", ("private float? _currentValue;", "private float? _currentValue;\n    internal long CaseUpdated;"),
         ("_currentValue = value;", f"_currentValue = value;\n            CaseUpdated = {HOST}.Now;"))
    edit(hw+"Motherboard/SuperIOHardware.cs", ("sealed class SuperIOHardware", "sealed partial class SuperIOHardware"))
    edit(hw+"Motherboard/Lpc/Nct677X.cs",
         ("internal class Nct677X", "internal partial class Nct677X"),
         ("Mutexes.ReleaseIsaBus();\n    }\n\n    /// <inheritdoc />\n    public void Close()",
          f"CasePoll = {HOST}.Now;\n        Mutexes.ReleaseIsaBus();\n    }}\n\n    /// <inheritdoc />\n    public void Close()"))
    edit(app+"LibreHardwareMonitor.csproj",
         ('Include="System.Text.Json" Version="10.0.3"', 'Include="System.Text.Json" Version="10.0.16"'))
    edit(app+"Program.cs", ("if (!AllRequiredFilesAvailable())",
         'string[] args = Environment.GetCommandLineArgs();\n'
         '        if (args.Length == 2 && args[1] == "--ct-case-watch")\n'
         f'            Environment.Exit({HOST}.RunWatch());\n        if (!AllRequiredFilesAvailable())'))
    edit(app+"UI/UpdateVisitor.cs",
         ("public void VisitComputer(IComputer computer)",
          "private readonly HardwareBar.Cooling.CoolingScan _cooling = new();\n\n    public void VisitComputer(IComputer computer)"),
         ("computer.Traverse(this);",
          "_cooling.Begin(computer);\n        try { computer.Traverse(this); }\n        finally { _cooling.End(); }"),
         ("hardware.Update();",
          f"long started = {HOST}.Now;\n        hardware.Update();\n        _cooling.Updated(hardware, started);"))
    edit(app+"UI/MainForm.cs",
         ("_computer.Open();", f"_computer.Open();\n        {HOST}.Start();"),
         ("if (node.Sensor.Control != null)",
          'if (node.Sensor.Control != null && node.Sensor.Identifier.ToString() != "/lpc/nct6798d/0/control/1")'),
         ("_computer.Close();\n            SaveConfiguration();", f"{HOST}.Suspend(true);\n            _computer.Close();\n            SaveConfiguration();"),
         ("timer.Enabled = false;\n        _computer.Close();", f"timer.Enabled = false;\n        {HOST}.Suspend(true);\n        _computer.Close();"),
         ("if (eventArgs.Mode == Microsoft.Win32.PowerModes.Resume)",
          f"if (eventArgs.Mode == Microsoft.Win32.PowerModes.Suspend) {HOST}.Suspend(false);\n"
          "        if (eventArgs.Mode == Microsoft.Win32.PowerModes.Resume)"),
         ("            _computer.Reset();", f"            {HOST}.Suspend(false);\n            _computer.Reset();\n            {HOST}.Resume();"),
         ("_systemTray.IsMainIconEnabled = false;\n        _computer.Reset();",
          f"_systemTray.IsMainIconEnabled = false;\n        {HOST}.Suspend(false);\n        _computer.Reset();\n        {HOST}.Resume();"))

    # Limit the old web API to local reads. No generic Set, POST or reset.
    http = app+"Utilities/HttpServer.cs"
    server = original(http)
    start = server.index("// validate that the selected IP exists")
    end = server.index("string prefix =", start)
    edit(http, (server[start:end], 'ListenerIp = "127.0.0.1";\n            '),
         ("HttpListenerRequest request = context.Request;",
          """HttpListenerRequest request = context.Request;
        if (!IPAddress.IsLoopback(request.RemoteEndPoint.Address) || request.HttpMethod != "GET" ||
            request.RawUrl != "/data.json")
        {
            context.Response.StatusCode = 405;
            context.Response.Close();
            return;
        }"""))


def build(work: Path, dotnet: str):
    work.mkdir(parents=True, exist_ok=True)
    source = work / "src"
    if source.exists() or (work / "build").exists():
        raise ValueError("Choose a fresh work directory to avoid mixing builds or modifying an existing checkout")
    subprocess.run(["git", "clone", "--depth", "1", "--branch", "v0.9.6", ORIGIN, source], check=True)
    if subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() != BASE:
        raise ValueError("Use an isolated build folder for LHM 0.9.6")
    prepare(source)
    subprocess.run([dotnet, "build", source / "LibreHardwareMonitor/LibreHardwareMonitor.csproj",
                    "-c", "Release", "-f", "net472", "-p:TargetFrameworks=net472", "-p:Platform=x64",
                    "-p:GeneratePackageOnBuild=false", "-p:RuntimeIdentifiers=",
                    "-p:InformationalVersion=0.9.6+ct.cooling.5", "-p:IncludeSourceRevisionInInformationalVersion=false",
                    "--source", "https://api.nuget.org/v3/index.json", "-o", work / "build"], check=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve(), sys.argv[2] if len(sys.argv) > 2 else "dotnet")
