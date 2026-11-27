import cv2, glob, os, json, time, numpy as np
from scipy.optimize import minimize
d=np.load('markers3d.npy',allow_pickle=True).item(); x=d['x']; P=d['P']; C=d['C']
K=np.load('K2.npy'); dist=np.load('dist2.npy')
cam={p:x[6*i:6*i+6] for i,p in enumerate(P)}
def ring(ks):
    X=np.array([C[k] for k in ks]); c=X.mean(0); u,s,vt=np.linalg.svd(X-c)
    Y=(X-c)@vt[:2].T; A=np.c_[2*Y,np.ones(len(Y))]; b=(Y**2).sum(1); z=np.linalg.lstsq(A,b,rcond=None)[0]
    return c+z[0]*vt[0]+z[1]*vt[1]
ca=ring([k for k in C if k<120]); cb=ring([k for k in C if k>=120]); ax0=(cb-ca)/np.linalg.norm(cb-ca)
e1=np.cross(ax0,[0,0,1.]); e1/=np.linalg.norm(e1); e2=np.cross(ax0,e1)
S0=113.0
files={os.path.basename(f)[9:15]:f for f in glob.glob('photos_all/**/*.jpg',recursive=True)}
SC=0.5; Kh=K.copy(); Kh[:2]*=SC
G={}
for p in P:
    g=cv2.imread(files[p],0)
    if g.shape[0]>g.shape[1]: g=cv2.rotate(g,cv2.ROTATE_90_CLOCKWISE)
    g=cv2.resize(g,None,fx=SC,fy=SC,interpolation=cv2.INTER_AREA).astype(np.float32)
    g=cv2.GaussianBlur(g,(0,0),1.0)
    gx=cv2.Sobel(g,cv2.CV_32F,1,0,ksize=3); gy=cv2.Sobel(g,cv2.CV_32F,0,1,ksize=3)
    m=np.hypot(gx,gy); cap=np.percentile(m,99); s_=np.median(m)+1e-3
    G[p]=(gx/cap,gy/cap,m.shape)
    cam[p]=cam[p]
print('images loaded',flush=True)
SS=np.arange(5.,481.,5.); RS=np.arange(8.,34.01,0.5); nS,nR=len(SS),len(RS)
def curves(prm):
    o0=prm[0]*e1+prm[1]*e2; o1=prm[2]*e1+prm[3]*e2
    A0=ca+(0-S0)*ax0+o0; A1=ca+(480-S0)*ax0+o1; ax=(A1-A0)/np.linalg.norm(A1-A0)
    E=np.zeros((nS,nR)); N=np.zeros(nS)
    for p in P:
        R=cv2.Rodrigues(cam[p][:3])[0]; t=cam[p][3:]; Cc=-R.T@t
        gx,gy,(H,W)=G[p]
        A=A0[None]+SS[:,None]*ax[None]          # nS x 3
        v=A-Cc; vp=v-(v@ax)[:,None]*ax; L=np.linalg.norm(vp,axis=1); u=vp/L[:,None]; w=np.cross(ax,u)
        for sg in (1,-1):
            rr=RS[None,:]/L[:,None]
            n=(-rr)[...,None]*u[:,None,:]+sg*np.sqrt(np.clip(1-rr**2,0,1))[...,None]*w[:,None,:]
            X=A[:,None,:]+RS[None,:,None]*n
            ip,_=cv2.projectPoints(X.reshape(-1,3),cam[p][:3],t,Kh,dist); ip=ip.reshape(nS,nR,2)
            dv=np.gradient(ip,axis=1); dn=dv/(np.linalg.norm(dv,axis=2,keepdims=True)+1e-9)
            xi=np.round(ip[...,0]).astype(int); yi=np.round(ip[...,1]).astype(int)
            ok=((xi>2)&(xi<W-3)&(yi>2)&(yi<H-3)).all(1)
            xi=np.clip(xi,0,W-1); yi=np.clip(yi,0,H-1)
            e=np.abs(gx[yi,xi]*dn[...,0]+gy[yi,xi]*dn[...,1]); e=np.minimum(e,1.0)
            E[ok]+=e[ok]; N[ok]+=1
    return E/np.maximum(N,1)[:,None], N
LAM=0.08   # penalty per mm radius change between stations
def dp(E):
    cost=-E; jump=LAM*np.abs(RS[:,None]-RS[None,:])
    acc=cost[0].copy(); bp=np.zeros((nS,nR),int)
    for i in range(1,nS):
        tot=acc[:,None]+jump; bp[i]=np.argmin(tot,0); acc=tot[bp[i],np.arange(nR)]+cost[i]
    path=[int(np.argmin(acc))]
    for i in range(nS-1,0,-1): path.append(bp[i][path[-1]])
    path=path[::-1]; return float(acc.min()), RS[path]
t0=time.time(); E,N=curves(np.zeros(4)); f0,r0=dp(E); print('initial axis: score %.2f (%.1fs)'%(-f0,time.time()-t0),flush=True)
hist=[]
def obj(prm):
    E,_=curves(prm); f,_=dp(E); hist.append((f,prm.copy())); return f
res=minimize(obj,np.zeros(4),method='Nelder-Mead',options={'initial_simplex':np.vstack([np.zeros(4),np.eye(4)*4]),'maxfev':160,'xatol':0.2,'fatol':1e-3})
E,N=curves(res.x); f,r=dp(E)
print('axis offsets (mm) at s=0: %.1f %.1f  at s=480: %.1f %.1f   score %.2f'%(*res.x,-f))
# per-station confidence: peak sharpness of E around chosen r
conf=[]
for i,s in enumerate(SS):
    j=int(np.argmin(np.abs(RS-r[i]))); pk=E[i,j]; base=np.median(E[i]); conf.append(pk/(base+1e-6))
json.dump({'axis':res.x.tolist(),'s':SS.tolist(),'r':r.tolist(),'conf':conf,'N':N.tolist(),'E':E.tolist(),'RS':RS.tolist()},open('fit_out.json','w'))
for s,rv,c,n in zip(SS,r,conf,N):
    print('s %3d  OD %5.1f  peak/median %.2f  views %d'%(s,2*rv,c,n))
