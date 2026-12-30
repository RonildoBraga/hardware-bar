#requires -Version 7.3
# Test the same decision logic as the monitor, with no sensor or driver access.
$ErrorActionPreference = 'Stop'
$policy = Get-Content -Raw -LiteralPath "$PSScriptRoot\..\cooling\FanPolicy.cs"
Add-Type -TypeDefinition ($policy + [Environment]::NewLine + @'
public static class PolicyTests {
    static void Check(bool ok, string reason) {
        if (!ok) throw new Exception(reason);
    }
    public static void Run() {
        foreach (Profile profile in new[] {Profile.Quiet,Profile.Balanced}) {
            int previous = 0;
            for (int c=1; c<=110; c++) {
                int level = FanPolicy.Curve(profile,c,1);
                Check(level >= 20 && level <= 100 && level >= previous, "monotone safe bounds");
                Check(level == FanPolicy.Curve(profile,1,Math.Max(1,c-5)), "GPU offset");
                previous = level;
            }
        }
        for (int c=1; c<=110; c++)
            Check(FanPolicy.Curve(Profile.Quiet,c,1) <= FanPolicy.Curve(Profile.Balanced,c,1),"Quiet is never louder");
        Check(FanPolicy.Curve(Profile.Quiet,75,45) <= 35,"Quiet under ordinary load");
        Check(FanPolicy.Curve(Profile.Quiet,90,45) == 100,"Quiet still protects");
        var p = new FanPolicy();
        var s = new Reading {Time=1000, Cpu=48, Gpu=39, Rpm=350, Pump=2400, PumpDuty=80, Duty=10};
        Check(p.Mode == Profile.Auto, "default");
        p.Select(Profile.Balanced,1000);
        Check(p.Check(1000,1000,s,false)==null && p.Step(s)==null && p.Target==20, "floor");
        s.Time+=1000; s.Cpu=75; s.Duty=p.Target;
        p.Step(s); Check(p.Target==28, "ramp up");
        p.Step(s); Check(p.Target==28, "never ramp twice on one poll");
        s.Time+=1000; s.Gpu=80; s.Duty=p.Target;
        p.Step(s); Check(p.Target==100 && p.Hot, "GPU emergency");
        s.Time+=1000; s.Gpu=74; s.Duty=100;
        p.Step(s); Check(p.Target==100 && p.Hot, "hot hysteresis");
        s.Time+=1000; s.Cpu=45; s.Gpu=40;
        p.Step(s); Check(p.Target==100 && !p.Hot, "cooldown");
        s.Time+=5000; p.Step(s); Check(p.Target==97, "ramp down");
        s.Time+=1000; s.Cpu=90;
        p.Step(s); Check(p.Target==100 && p.Hot, "CPU emergency");
        Check(p.Check(s.Time,0,s,false)=="Link lost", "dead client");
        Check(p.Check(s.Time+3001,s.Time+3001,s,false)=="Stale sensors", "stale data");
        Check(p.Check(s.Time,s.Time,null,false)=="No sensors", "missing sensor");
        Check(p.Check(s.Time,s.Time,s,true)=="Other control", "competing writer");
        s.Rpm=0; Check(s.Fault(s.Time)=="Check fan", "stall");
        s.Rpm=750; s.Pump=0; Check(s.Fault(s.Time)=="Check pump", "pump");
        s.Pump=2400;
        foreach (float duty in new[] {79.9f, 101, float.NaN}) {
            s.PumpDuty=duty;
            Check(s.Fault(s.Time)=="Check pump", "bad or missing pump level");
        }
        foreach (float duty in new[] {80f, 88, 100}) {
            s.PumpDuty=duty;
            Check(s.Fault(s.Time)==null, "valid pump level");
        }
        s.Cpu=float.NaN; Check(s.Fault(s.Time)=="Check sensors", "nan");
        s.Cpu=50; s.Duty=15;
        p=new FanPolicy(); p.Select(Profile.Boost,0); p.Step(s);
        Check(p.Target==100 && p.Expires==60000, "boost");
        p.Select(Profile.Boost,50000);
        s.Time=60000; Check(p.Check(60000,60000,s,false)=="Auto", "boost cannot extend itself");
        s.Time++; Check(p.Step(s)==null, "allow tach lag");
        s.Time++; Check(p.Step(s)==null, "allow tach lag");
        s.Time++; Check(p.Step(s)=="Level mismatch", "wrong output");
        p=new FanPolicy();
        p.Adjust(true); Check(p.Manual==0 && p.Mode==Profile.Auto,"step cannot arm");
        p.Select(Profile.Manual,0);
        Check(p.Manual==30,"manual starting point");
        p.Adjust(true); Check(p.Manual==35,"manual up");
        p.Adjust(false); Check(p.Manual==30,"manual down");
        for(int i=0;i<30;i++) p.Adjust(true);
        Check(p.Manual==100,"manual ceiling");
        for(int i=0;i<30;i++) p.Adjust(false);
        Check(p.Manual==10,"unidentified fan must keep running");
        s.Duty=20; s.Cpu=45; s.Gpu=42;
        s.Time++; p.Step(s); Check(p.Target==20 && p.Limited,"verify cool readings before going below 20");
        for(int i=1;i<=20;i++) {
            s.Time+=1000; s.Duty=p.Target;
            Check(p.Step(s)==null && p.Target>=10,"manual ramp stays clear of stall band");
            if(i<10) Check(p.Target==20, "wait for stable temperatures");
        }
        Check(p.Target==10 && !p.Limited,"lowest running speed");
        s.Rpm=0; Check(p.Check(s.Time,s.Time,s,false)=="Check fan","unexpected zero at lowest speed");
        s.Rpm=320; s.Duty=10; s.Time+=1000; s.Gpu=55; p.Step(s);
        Check(p.Target==20 && p.Limited,"heat immediately raises running floor");
        s.Duty=20; s.Gpu=42;
        s.Time++; s.Cpu=85; p.Step(s);
        Check(p.Manual==10 && p.Limited && p.Target==28,"thermal guard and ramp");
        s.Time++; s.Duty=28; s.Cpu=50; s.Gpu=80; p.Step(s);
        Check(p.Hot && p.Target==100 && p.Manual==10,"emergency outranks manual");
        s.Time++; s.Duty=100; s.Gpu=74; p.Step(s);
        Check(p.Hot && p.Target==100,"manual hysteresis");
        Check(p.Check(s.Time,s.Time-3001,s,false)=="Link lost","manual lease");
        Check(p.Check(s.Time,s.Time,s,true)=="Other control","manual conflict");
        p.Select(Profile.Quiet,s.Time); p.Adjust(true);
        Check(p.Manual==0 && !p.Limited,"manual steps cannot change another mode");

        // One second spikes from a working CPU leave a manual setting alone.
        p=new FanPolicy(); p.Select(Profile.Manual,0,60);
        Reading last=null; long clock=0;
        Action<float,float> feed = (cpu,gpu) => {
            var r=new Reading {Time=clock+=1000, Cpu=cpu, Gpu=gpu, Rpm=1800, Pump=2400, PumpDuty=80,
                Duty=last==null ? 60 : p.Target};
            r.Smooth(last); last=r;
            Check(p.Step(r)==null,"replay");
        };
        for(int i=0;i<60;i++) { feed(i%10==9 ? 99 : 73,55); Check(p.Target==60 && !p.Limited && !p.Hot,"spike"); }
        // Sustained heat still raises the minimum and then forces full speed.
        for(int i=0;i<40;i++) feed(86,55);
        Check(p.Limited && !p.Hot && p.Target>=60 && p.Target<100,"sustained heat raises the minimum");
        for(int i=0;i<40;i++) feed(93,55);
        Check(p.Hot && p.Target==100,"sustained emergency");
        for(int i=0;i<60;i++) feed(70,55);
        Check(!p.Hot && !p.Limited && p.Target==60,"manual setting returns");
        for(int i=0;i<4;i++) feed(97,55);
        Check(p.Hot && p.Target==100,"three seconds near the limit");
        p=new FanPolicy(); p.Select(Profile.Manual,0,30); last=null;
        feed(60,79.5f); feed(60,80);
        Check(p.Hot && p.Target==100,"GPU limit is immediate");

        // Picking Manual while the motherboard runs the fan flat out.
        p=new FanPolicy(); p.Select(Profile.Manual,0,40); last=null;
        clock+=1000; last=new Reading {Time=clock, Cpu=72, Gpu=50, Rpm=2600, Pump=2400, PumpDuty=80, Duty=100};
        Check(p.Step(last)==null && p.Target==88,"falls at once");
        for(int i=0;i<4;i++) feed(72,50);
        Check(p.Target==40 && !p.Limited,"manual level within seconds");
        // After heat raised the speed it waits, then falls just as fast.
        for(int i=0;i<40;i++) feed(93,50);
        Check(p.Target==100 && p.Hot,"guard");
        int hold=0;
        while(p.Hot || p.Limited) feed(72,50);
        while(p.Target==100) { feed(72,50); hold++; }
        Check(hold>=4 && hold<=6,"holds after the guard releases");
        for(int i=0;i<5;i++) feed(72,50);
        Check(p.Target==40,"returns to the manual level");

        // Only a simulated, positively identified, stop-capable fan.
        p=new FanPolicy(allowFanStop:true);
        p.Select(Profile.Manual,0);
        for(int i=0;i<7;i++) p.Adjust(false);
        Check(p.Manual==0 && !p.Stopped,"no takeover at zero");
        s.Time=0; s.Cpu=42; s.Gpu=46; s.Duty=20;
        for(int i=0;i<25;i++) {
            s.Time+=1000;
            Check(p.Check(s.Time,s.Time,s,false)==null && p.Step(s)==null,"intentional stop");
            Check(p.Target==0 || p.Target>=10,"skip stall band");
            s.Duty=p.Target;
            if(p.Stopped) s.Rpm=0;
        }
        Check(p.Stopped && p.Target==0,"zero holds");
        s.PumpDuty=79; Check(p.Check(s.Time,s.Time,s,false)=="Check pump","pump guard while stopped");
        s.PumpDuty=80; s.Rpm=float.NaN;
        Check(p.Check(s.Time,s.Time,s,false)=="Check fan","no missing tach exemption");
        s.Rpm=0; s.Cpu=60; s.Time+=1000;
        Check(p.Step(s)==null && p.Target>=30 && p.Restarting,"automatic restart pulse");
        s.Duty=p.Target;
        Check(p.Check(s.Time+1000,s.Time,s,false)==null,"allow spin up");
        Check(p.Check(s.Time+3000,s.Time,s,false)=="Check fan","failed restart");
        s.Time+=2000; s.Rpm=1030; p.Step(s);
        Check(!p.Restarting && !p.Stopped,"tach recovery");
        p.Adjust(true); Check(p.Manual==10,"skip stall band on manual restart");
    }
}
'@)
[HardwareBar.Cooling.PolicyTests]::Run()
Write-Output 'Cooling policy tests passed'
