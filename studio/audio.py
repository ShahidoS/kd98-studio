"""Shared-mode Windows WASAPI loopback and a windowed FFT."""

from collections import deque
import ctypes as c
import math
import struct
import sys
import threading
import time
import uuid


FFT_SIZE = 2048
WINDOW = tuple(.5-.5*math.cos(math.tau*i/(FFT_SIZE-1)) for i in range(FFT_SIZE))
BITS = int(math.log2(FFT_SIZE))
ORDER = tuple(int(f"{i:0{BITS}b}"[::-1],2) for i in range(FFT_SIZE))
KERNELS = tuple(tuple(complex(math.cos(-math.tau*j/size),math.sin(-math.tau*j/size)) for j in range(size//2))
                for size in (2**i for i in range(1,BITS+1)))


def fft(samples):
    data = [complex(samples[i]*WINDOW[i],0) for i in ORDER]
    for weights in KERNELS:
        half = len(weights)
        for start in range(0,FFT_SIZE,half*2):
            for offset, weight in enumerate(weights):
                a,b = start+offset,start+offset+half
                first,second = data[a],data[b]*weight
                data[a],data[b]=first+second,first-second
    return [abs(value)*4/FFT_SIZE for value in data[:FFT_SIZE//2]]


def spectrum(samples, rate):
    magnitudes = fft(samples)
    def band(low,high):
        first = max(1,math.ceil(low*FFT_SIZE/rate))
        last = max(first+1,math.ceil(high*FFT_SIZE/rate))
        magnitude = max(magnitudes[first:last],default=0)
        return min(1.,max(0.,(20*math.log10(max(magnitude,1e-6))+62)/62))
    bins = [42*(13500/42)**(i/16) for i in range(17)]
    return [band(a,b) for a,b in zip(bins,bins[1:])], band(40,150),band(150,2100),band(2100,10000)


def guid(text):
    return (c.c_ubyte*16).from_buffer_copy(uuid.UUID(text).bytes_le)


CLSID = guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
ENUM = guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
AUDIO = guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
CAPTURE = guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
VOLUME = guid("5CDF2C82-841E-4546-9722-0CF74078229A")
POINTER = c.c_void_p
INT = c.c_uint32
HRESULT = c.c_int32


def check(result):
    if result < 0:
        raise OSError(f"WASAPI 0x{result & 0xffffffff:08X}")


def call(pointer, index, result, arguments, *values):
    table = c.cast(pointer,c.POINTER(c.POINTER(POINTER))).contents
    return c.WINFUNCTYPE(result,POINTER,*arguments)(table[index])(pointer,*values)


def query(pointer,index,arguments,*values):
    check(call(pointer,index,HRESULT,arguments,*values))


class Loopback:
    def __init__(self, receive):
        self.receive = receive
        self.stop = threading.Event()
        self.thread = None
        self.status = ""

    def enable(self,on):
        if not on:
            self.stop.set()
            if self.thread and self.thread.is_alive():
                self.thread.join(1)
            return
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread=threading.Thread(target=self.run,daemon=True,name="WASAPI loopback")
        self.thread.start()

    def run(self):
        if sys.platform != "win32":
            self.status = "WASAPI доступен в Windows."
            return
        try:
            self.status = "Подключение к системному звуку…"
            self.capture()
            self.status = ""
        except (OSError, ValueError, c.ArgumentError) as error:
            self.status = str(error)

    def capture(self):
        ole = c.OleDLL("ole32")
        ole.CoInitializeEx(None,0)
        interfaces = []
        format_ptr=POINTER()
        out=c.POINTER(POINTER)
        def new():
            value=POINTER()
            interfaces.append(value)
            return value
        client=POINTER()
        try:
            enumerator,device = new(),new()
            ole.CoCreateInstance(c.byref(CLSID),None,23,c.byref(ENUM),c.byref(enumerator))
            query(enumerator,4,(c.c_int,c.c_int,out),0,1,c.byref(device))
            client=new()
            query(device,3,(POINTER,INT,POINTER,out),c.byref(AUDIO),23,None,c.byref(client))
            query(client,8,(out,),c.byref(format_ptr))
            tag,channels,rate,_,align,bits,extra = struct.unpack("<HHIIHHH",c.string_at(format_ptr,18))
            if tag==0xfffe and extra>=22:
                tag=struct.unpack("<I",c.string_at(format_ptr.value+24,4))[0]
            sample = {(3,32):("f",1),(1,16):("h",32768),(1,32):("i",2147483648)}.get((tag,bits))
            if not sample or not channels or align != bits//8*channels:
                raise ValueError(f"Формат аудиоустройства не поддерживается ({bits} бит).")
            char,scale = sample
            query(client,3,(c.c_int,INT,c.c_int64,c.c_int64,POINTER,POINTER),
                  0,0x20000,1_000_000,0,format_ptr,None)
            capture=new()
            query(client,14,(POINTER,out),c.byref(CAPTURE),c.byref(capture))
            microphone,volume = new(),new()
            try:
                query(enumerator,4,(c.c_int,c.c_int,out),1,1,c.byref(microphone))
                query(microphone,3,(POINTER,INT,POINTER,out),c.byref(VOLUME),23,None,c.byref(volume))
            except OSError:
                pass
            query(client,10,())
            self.status="Системный звук"
            queue=deque(maxlen=FFT_SIZE)
            left=right=left_peak=right_peak=0.
            last_samples=analysis=last_beat=0.
            frames,flags,count = INT(),INT(),INT()
            while not self.stop.wait(.012):
                now=time.monotonic()
                query(capture,5,(c.POINTER(INT),),c.byref(count))
                while count.value:
                    memory=POINTER()
                    query(capture,3,(out,c.POINTER(INT),c.POINTER(INT),POINTER,POINTER),
                          c.byref(memory),c.byref(frames),c.byref(flags),None,None)
                    try:
                        count_frames = frames.value
                        if memory and not flags.value&2:
                            raw=c.string_at(memory,count_frames*align)
                            lsum=rsum=0.
                            for values in struct.iter_unpack("<"+char*channels,raw):
                                a,b=values[0]/scale,values[min(1,channels-1)]/scale
                                if not math.isfinite(a) or not math.isfinite(b):
                                    a=b=0.
                                queue.append((a+b)/2)
                                lsum+=a*a
                                rsum+=b*b
                            if count_frames:
                                left=max(left,min(1,math.sqrt(lsum/count_frames)*3))
                                right=max(right,min(1,math.sqrt(rsum/count_frames)*3))
                        else:
                            queue.extend([0.]*min(FFT_SIZE,count_frames))
                        last_samples=now
                    finally:
                        query(capture,4,(INT,),frames.value)
                    query(capture,5,(c.POINTER(INT),),c.byref(count))
                if now-analysis<.05:
                    continue
                analysis=now
                if now-last_samples>.16:
                    queue.clear()
                bands,bass,mid,high = spectrum(tuple(queue),rate) if len(queue)==FFT_SIZE else ([0.]*16,0.,0.,0.)
                if bass>.55 and now-last_beat>.24:
                    last_beat=now
                left_peak,right_peak=max(left,left_peak-.035),max(right,right_peak-.035)
                state={"audio.bands":bands,"audio.bass":bass,"audio.mid":mid,"audio.high":high,
                       "audio.volume":max(left,right),"audio.peak_at":last_beat,"audio.left":left,"audio.right":right,
                       "audio.left.peak":left_peak,"audio.right.peak":right_peak}
                if volume:
                    muted=c.c_int()
                    if call(volume,15,HRESULT,(c.POINTER(c.c_int),),c.byref(muted))>=0:
                        state["mic_muted"]=bool(muted.value)
                self.receive(state)
                left*=.76
                right*=.76
        finally:
            if client:
                call(client,11,HRESULT,())
            if format_ptr:
                ole.CoTaskMemFree.argtypes=(POINTER,)
                ole.CoTaskMemFree(format_ptr)
            for value in reversed(interfaces):
                if value:
                    call(value,2,INT,())
            ole.CoUninitialize()
