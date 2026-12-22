using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace Tectra.Deployment {
    public sealed class ChildResult {
        public bool Started, TimedOut, DrainTimedOut, Drained, TerminationConfirmed, OutputTruncated;
        public int? ExitCode;
        public int NativeError;
        public long ElapsedMs;
        public string ErrorType = "", Stdout = "", Stderr = "";
    }
    // Windows 10+; use creation-time job assignment and a restricted inherited handle list.
    // No PID lookup, shell, async readers, external executable or breakaway permission.
    public static class ChildProcess {
        [StructLayout(LayoutKind.Sequential)] struct Security { public int size; public IntPtr descriptor; public int inherit; }
        [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct Startup {
            public int size; public IntPtr reserved, desktop, title;
            public int x,y,xSize,ySize,xChars,yChars,fill,flags;
            public short show,reservedSize; public IntPtr reservedBytes,input,output,error;
        }
        [StructLayout(LayoutKind.Sequential)] struct StartupEx { public Startup info; public IntPtr attributes; }
        [StructLayout(LayoutKind.Sequential)] struct ProcessInfo { public IntPtr process, thread; public int pid,tid; }
        [StructLayout(LayoutKind.Sequential)] struct BasicLimits {
            public long processTime,jobTime; public uint flags; public UIntPtr min,max; public uint active;
            public UIntPtr affinity; public uint priority,scheduling;
        }
        [StructLayout(LayoutKind.Sequential)] struct ExtendedLimits {
            public BasicLimits basic; public ulong readOps,writeOps,otherOps,readBytes,writeBytes,otherBytes;
            public UIntPtr processMemory,jobMemory,peakProcess,peakJob;
        }
        [StructLayout(LayoutKind.Sequential)] struct Accounting {
            public long user,kernel,periodUser,periodKernel; public uint faults,total,active,terminated;
        }
        [DllImport("kernel32.dll", SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr a, IntPtr name);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetInformationJobObject(IntPtr j,int c,ref ExtendedLimits v,uint size);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr j,int c,out Accounting v,uint size,IntPtr returned);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool TerminateJobObject(IntPtr j,uint code);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool CreatePipe(out IntPtr read,out IntPtr write,ref Security s,uint size);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetHandleInformation(IntPtr h,uint mask,uint flags);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool InitializeProcThreadAttributeList(IntPtr list,int count,int flags,ref IntPtr size);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool UpdateProcThreadAttribute(IntPtr list,uint flags,IntPtr attribute,IntPtr value,IntPtr size,IntPtr prev,IntPtr returned);
        [DllImport("kernel32.dll")] static extern void DeleteProcThreadAttributeList(IntPtr list);
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)] static extern bool CreateProcessW(string app,StringBuilder cmd,IntPtr pa,IntPtr ta,bool inherit,uint flags,IntPtr env,string cwd,ref StartupEx si,out ProcessInfo pi);
        [DllImport("kernel32.dll", SetLastError=true)] static extern uint WaitForSingleObject(IntPtr h,uint ms);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool GetExitCodeProcess(IntPtr h,out uint code);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool PeekNamedPipe(IntPtr h,IntPtr buf,uint size,IntPtr read,out uint available,IntPtr left);
        [DllImport("kernel32.dll", SetLastError=true)] static extern bool ReadFile(IntPtr h,[Out] byte[] buf,uint size,out uint read,IntPtr overlapped);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
        static void Check(bool ok) { if (!ok) throw new Win32Exception(Marshal.GetLastWin32Error()); }
        static void Close(ref IntPtr h) { if(h!=IntPtr.Zero) {CloseHandle(h); h=IntPtr.Zero;} }
        static uint Active(IntPtr job) { Accounting a; Check(QueryInformationJobObject(job,1,out a,(uint)Marshal.SizeOf(typeof(Accounting)),IntPtr.Zero)); return a.active; }
        public static string Quote(string arg) {
            if (arg == null || arg.IndexOf('\0') >= 0) throw new ArgumentException("Invalid argument");
            StringBuilder b = new StringBuilder("\""); int slashes = 0;
            foreach (char c in arg) {
                if (c == '\\') { slashes++; continue; }
                if (c == '"') b.Append('\\', slashes * 2 + 1);
                else b.Append('\\', slashes);
                b.Append(c); slashes = 0;
            }
            b.Append('\\', slashes * 2); return b.Append('"').ToString();
        }
        sealed class Capture : IDisposable {
            readonly byte[] buffer=new byte[8192]; readonly MemoryStream data=new MemoryStream(); readonly int limit;
            public bool Eof,Truncated;
            public Capture(int limit) { this.limit=limit; }
            public bool Pump(IntPtr pipe) {
                if(Eof) return false;
                uint available,n;
                if(!PeekNamedPipe(pipe,IntPtr.Zero,0,IntPtr.Zero,out available,IntPtr.Zero)) {
                    int e=Marshal.GetLastWin32Error(); if(e==109 || e==232) { Eof=true; return false; } throw new Win32Exception(e);
                }
                if(available==0) return false;
                if(!ReadFile(pipe,buffer,Math.Min(available,(uint)buffer.Length),out n,IntPtr.Zero)) {
                    int e=Marshal.GetLastWin32Error(); if(e==109 || e==232) { Eof=true; return false; } throw new Win32Exception(e);
                }
                int keep=Math.Min((int)n,limit-(int)data.Length);
                if(keep>0) data.Write(buffer,0,keep); if(keep<n) Truncated=true;
                return n>0;
            }
            public string Snapshot() { return Console.OutputEncoding.GetString(data.ToArray()); }
            public void Dispose() { data.Dispose(); }
        }
        static void Record(ChildResult r,Exception ex) { if(r.ErrorType.Length==0) {r.ErrorType=ex.GetType().FullName; Win32Exception w=ex as Win32Exception; if(w!=null) r.NativeError=w.NativeErrorCode;} }
        public static ChildResult Run(string executable,string[] arguments,int timeout,int limit) {
            ChildResult r=new ChildResult(); Stopwatch clock=Stopwatch.StartNew();
            Capture output=new Capture(Math.Max(0,Math.Min(limit,262144))),error=new Capture(Math.Max(0,Math.Min(limit,262144)));
            IntPtr job=IntPtr.Zero,ro=IntPtr.Zero,wo=IntPtr.Zero,re=IntPtr.Zero,we=IntPtr.Zero,ri=IntPtr.Zero,wi=IntPtr.Zero;
            IntPtr attrs=IntPtr.Zero,handles=IntPtr.Zero,jobs=IntPtr.Zero; bool initialized=false;
            ProcessInfo pi=new ProcessInfo();
            try {
                if(!Path.IsPathRooted(executable)||!File.Exists(executable)||timeout<=0||limit<=0||limit>262144) throw new ArgumentException("Invalid process input");
                job=CreateJobObject(IntPtr.Zero,IntPtr.Zero); Check(job!=IntPtr.Zero);
                ExtendedLimits limits=new ExtendedLimits(); limits.basic.flags=0x2000; // KILL_ON_JOB_CLOSE
                Check(SetInformationJobObject(job,9,ref limits,(uint)Marshal.SizeOf(typeof(ExtendedLimits))));
                Security s=new Security(); s.size=Marshal.SizeOf(typeof(Security)); s.inherit=1;
                Check(CreatePipe(out ro,out wo,ref s,0)); Check(SetHandleInformation(ro,1,0));
                Check(CreatePipe(out re,out we,ref s,0)); Check(SetHandleInformation(re,1,0));
                Check(CreatePipe(out ri,out wi,ref s,0)); Check(SetHandleInformation(wi,1,0));
                IntPtr bytes=IntPtr.Zero; InitializeProcThreadAttributeList(IntPtr.Zero,2,0,ref bytes);
                if(bytes==IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
                attrs=Marshal.AllocHGlobal(bytes); Check(InitializeProcThreadAttributeList(attrs,2,0,ref bytes)); initialized=true;
                handles=Marshal.AllocHGlobal(IntPtr.Size*3); Marshal.WriteIntPtr(handles,0,ri); Marshal.WriteIntPtr(handles,IntPtr.Size,wo); Marshal.WriteIntPtr(handles,IntPtr.Size*2,we);
                jobs=Marshal.AllocHGlobal(IntPtr.Size); Marshal.WriteIntPtr(jobs,job);
                Check(UpdateProcThreadAttribute(attrs,0,new IntPtr(0x20002),handles,new IntPtr(IntPtr.Size*3),IntPtr.Zero,IntPtr.Zero));
                Check(UpdateProcThreadAttribute(attrs,0,new IntPtr(0x2000D),jobs,new IntPtr(IntPtr.Size),IntPtr.Zero,IntPtr.Zero));
                StartupEx si=new StartupEx(); si.info.size=Marshal.SizeOf(typeof(StartupEx)); si.info.flags=0x100;
                si.info.input=ri; si.info.output=wo; si.info.error=we; si.attributes=attrs;
                StringBuilder cmd=new StringBuilder(Quote(executable)+" "+String.Join(" ",Array.ConvertAll(arguments,Quote)));
                Check(CreateProcessW(executable,cmd,IntPtr.Zero,IntPtr.Zero,true,0x08080000,IntPtr.Zero,null,ref si,out pi)); // NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT
                r.Started=true; Close(ref pi.thread); Close(ref ri); Close(ref wi); Close(ref wo); Close(ref we);
                while(clock.ElapsedMilliseconds<timeout) {
                    bool progress=output.Pump(ro); progress=error.Pump(re)||progress;
                    uint wait=WaitForSingleObject(pi.process,0); if(wait==0xffffffff) throw new Win32Exception(Marshal.GetLastWin32Error());
                    if(wait==0 && !r.ExitCode.HasValue) {uint code; Check(GetExitCodeProcess(pi.process,out code)); r.ExitCode=unchecked((int)code);}
                    r.TerminationConfirmed=Active(job)==0 && r.ExitCode.HasValue;
                    r.Drained=output.Eof && error.Eof;
                    if(r.TerminationConfirmed && r.Drained) break;
                    if(!progress) Thread.Sleep(5);
                }
                if(!r.TerminationConfirmed) r.TimedOut=true; else if(!r.Drained) r.DrainTimedOut=true;
            } catch(Exception ex) {Record(r,ex);}
            finally {
                if(r.Started) {
                    try {
                        if(!r.TerminationConfirmed) Check(TerminateJobObject(job,1));
                        Stopwatch cleanup=Stopwatch.StartNew();
                        while(cleanup.ElapsedMilliseconds<5000) {
                            bool progress=output.Pump(ro); progress=error.Pump(re)||progress;
                            if(!r.ExitCode.HasValue && WaitForSingleObject(pi.process,0)==0) {uint code; Check(GetExitCodeProcess(pi.process,out code)); r.ExitCode=unchecked((int)code);}
                            r.TerminationConfirmed=Active(job)==0 && r.ExitCode.HasValue; r.Drained=output.Eof&&error.Eof;
                            if(r.TerminationConfirmed&&r.Drained) break; if(!progress) Thread.Sleep(5);
                        }
                    } catch(Exception ex) {Record(r,ex);}
                }
                Close(ref job); Close(ref pi.process); Close(ref pi.thread); Close(ref ro); Close(ref wo); Close(ref re); Close(ref we); Close(ref ri); Close(ref wi);
                if(initialized) DeleteProcThreadAttributeList(attrs); if(attrs!=IntPtr.Zero) Marshal.FreeHGlobal(attrs);
                if(handles!=IntPtr.Zero) Marshal.FreeHGlobal(handles); if(jobs!=IntPtr.Zero) Marshal.FreeHGlobal(jobs);
                try {r.Stdout=output.Snapshot(); r.Stderr=error.Snapshot();} catch(Exception ex) {Record(r,ex);}
                r.OutputTruncated=output.Truncated||error.Truncated; output.Dispose(); error.Dispose(); r.ElapsedMs=clock.ElapsedMilliseconds;
            }
            return r;
        }
    }
}
