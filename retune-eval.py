#!/usr/bin/env python3
# Metrics for retune output, see RETUNE-REQUIREMENTS.md.
# usage: retune-eval.py sven|claudia <dir with .retune files> [<name>] ...
import glob, os, bisect, math, sys
from collections import defaultdict
def nucleus(l): return l.endswith('=') or l[0] in 'aeiouEIOUYy29@6'
OBS={'z','v','Z','.b','.d','.g','b','d','g','j'}
SON={'m','n','N','l','r'}
# '!' (unlabelled material) is left out of M13
UNV={'_','?','.?','.p','.t','.k','p','t','k','p_}','t_}','k_}','f','s','S','x','C','h'}
q=lambda a,x: sorted(a)[int(x*(len(a)-1))] if a else float('nan')
def ma(x,h): return [sum(x[max(0,i-h):i+h+1])/len(x[max(0,i-h):i+h+1]) for i in range(len(x))]
def extrema(v, thr):
    # count turning points with hysteresis thr cents
    n=0; d=0; ref=v[0]
    for x in v[1:]:
        if d>=0 and x<ref-thr:
            if d>0: n+=1
            d=-1; ref=x
        elif d<=0 and x>ref+thr:
            if d<0: n+=1
            d=1; ref=x
        elif (d>0 and x>ref) or (d<0 and x<ref): ref=x
    return n
def run(who,d,lab):
    L=os.path.join(os.environ.get('VOICE',os.path.expanduser('~/src/spectmorph-vocalizer/voice')),lab)
    S=defaultdict(list); C=defaultdict(int)
    for path in glob.glob(d+'/*.retune'):
        item=os.path.basename(path).split('_')[3]
        if who=='claudia' and int(item)>450: continue
        fund=None; rows=[]
        for l in open(path):
            f=l.split()
            if f[0]=='#':
                if len(f)==3: fund=float(f[2])
                continue
            rows.append([float(x) for x in f[:4]]+[int(f[6]) if len(f)>6 else 0])
        step=rows[1][0]-rows[0][0]
        labels=[(float(l.split()[0])*1000,l.split()[2]) for l in open(os.path.join(L, os.path.basename(path)[:-7]+'.txt')) if len(l.split())>=3]
        st=[s for s,_ in labels]
        # voiced runs: steps, new turning points
        run_o=[]; run_y=[]; prev=None
        def flush():
            if len(run_o)>=5:
                C['ext_o']+=extrema(run_o,25); C['ext_y']+=extrema(run_y,25)
        seg=defaultdict(list)
        # M13: unvoiced labels more than 50 ms from both boundaries
        ends=st[1:]+[1e9]
        for t,fac,w,f0,vv in rows:
            k=bisect.bisect_right(st,t)-1
            if k>=0 and labels[k][1] in UNV and t-st[k]>50 and ends[k]-t>50:
                C['unv_n']+=1; C['unv_voiced']+=vv
                if abs(1200*math.log2(fac))>0.5: C['unv_retuned']+=1
        for t,fac,w,f0,vv in rows:
            o=1200*math.log2(f0/fund) if f0>0 else None
            if o is None or abs(o)>2000:
                flush(); run_o=[]; run_y=[]; prev=None; continue
            y=1200*math.log2(f0*fac/fund)
            run_o.append(o); run_y.append(y)
            C['n']+=1
            if abs(y)>300.5: C['out']+=1
            if prev and abs(y-prev[0])-abs(o-prev[1])>60: C['steps']+=1
            prev=(y,o)
            if w>=1:
                k=max(0,bisect.bisect_right(st,t)-1)
                seg[k].append((t,o,y))
        flush()
        for k,v in seg.items():
            p=labels[k][1]
            if nucleus(p):
                n=len(v); e=int(30/step); m=int(150/step)
                if n<=2*m: continue
                o=[x[1] for x in v]; y=[x[2] for x in v]; h=int(50/step)
                mo=ma(o,h); my=ma(y,h); mid=range(m,n-m)
                S['lvl']+=[abs(my[i]) for i in mid]
                S['vib_o'].append(math.sqrt(sum((o[i]-mo[i])**2 for i in mid)/len(mid)))
                S['vib_y'].append(math.sqrt(sum((y[i]-my[i])**2 for i in mid)/len(mid)))
                S['edge']+=[abs(y[i]) for i in list(range(e))+list(range(n-e,n))]
                core=sorted(o[n//4:3*n//4]); med=core[len(core)//2]
                corr=sorted(y[i]-o[i] for i in range(n//4,3*n//4)); cm=abs(corr[len(corr)//2])
                if abs(med)<=10: S['nice'].append(cm)
                elif abs(med)>=30: S['bad'].append(cm); S['bad_left'].append(abs(sorted(y[n//4:3*n//4])[len(core)//2]))
                if min(o[:e])<-150: S['over'].append(max(y[e:m]))
            elif p in OBS and len(v)>=4:
                ys=[x[2] for x in v]; os_=[x[1] for x in v]
                S['dip_y'].append(max(abs(x) for x in ys)); S['dip_o'].append(max(abs(x) for x in os_))
                S['pin'].append(sum(1 for x in ys if abs(x)>270)/len(ys))
                # shape kept: correlation of output with input within the dip
                if len(v)>=6:
                    mo_=sum(os_)/len(os_); my_=sum(ys)/len(ys)
                    cov=sum((a-mo_)*(b-my_) for a,b in zip(os_,ys)); va=sum((a-mo_)**2 for a in os_); vb=sum((b-my_)**2 for b in ys)
                    if va>0 and vb>0: S['shape'].append(cov/math.sqrt(va*vb))
            elif p in SON and len(v)>=4:
                S['son_move_o'].append(max(x[1] for x in v)-min(x[1] for x in v))
                S['son_move_y'].append(max(x[2] for x in v)-min(x[2] for x in v))
    return S,C
if len(sys.argv) < 3:
    sys.exit("usage: retune-eval.py sven|claudia <retune dir> [<retune dir> ...]")
who=sys.argv[1]; lab={'sven':'sven-test','claudia':'claudia-test'}[who]
for d in sys.argv[2:]:
    name=os.path.basename(os.path.normpath(d))
    if True:
        S,C=run(who,d,lab)
        print(f"-- {name}")
    pr=lambda k,txt: print(f"   {k:4} {txt}")
    pr('M1',f"pitched frames outside ±300 c: {C['out']} of {C['n']}")
    pr('M2',f"steps >60 c/frame added by retuning: {C['steps']}")
    pr('M3',f"correction of in-tune vowels (|offset|<=10 c, n={len(S['nice'])}): median {q(S['nice'],.5):.1f} c, p90 {q(S['nice'],.9):.1f} c")
    pr('M4',f"off vowels (>=30 c, n={len(S['bad'])}): offset left median {q(S['bad_left'],.5):.0f} c, p90 {q(S['bad_left'],.9):.0f} c (correction median {q(S['bad'],.5):.0f} c)")
    pr('M5',f"vibrato rms in vowel middles: sung {q(S['vib_o'],.5):.1f} -> out {q(S['vib_y'],.5):.1f} c")
    pr('M6',f"overshoot after a low vowel onset: median {q(S['over'],.5):.0f} c, p90 {q(S['over'],.9):.0f} c")
    pr('M7',f"first/last 30 ms of vowels, |pitch|: p90 {q(S['edge'],.9):.0f} c, p99 {q(S['edge'],.99):.0f} c")
    pr('M8',f"obstruent dip shape correlation: p10 {q(S['shape'],.1):.2f}, median {q(S['shape'],.5):.2f}")
    pr('M9',f"obstruent dips more than half pinned at >270 c: {100*sum(1 for x in S['pin'] if x>.5)/max(1,len(S['pin'])):.1f}%")
    pr('M10',f"obstruent dip peak: sung median/p90 {q(S['dip_o'],.5):.0f}/{q(S['dip_o'],.9):.0f} -> out {q(S['dip_y'],.5):.0f}/{q(S['dip_y'],.9):.0f} c")
    pr('M11',f"sonorant range: sung median {q(S['son_move_o'],.5):.0f} -> out {q(S['son_move_y'],.5):.0f} c")
    pr('M12',f"turning points: sung {C['ext_o']} -> out {C['ext_y']} ({100*(C['ext_y']-C['ext_o'])/max(1,C['ext_o']):+.1f}%)")
    pr('M13',f"unvoiced labels >50 ms from boundary (n={C['unv_n']}): pYIN voiced {100*C['unv_voiced']/max(1,C['unv_n']):.2f}%, retuned {100*C['unv_retuned']/max(1,C['unv_n']):.2f}%")
    print(f"   vowel mid level |avg| median/p90 {q(S['lvl'],.5):.0f}/{q(S['lvl'],.9):.0f} c (info)")
