import cv2, json, glob, os, numpy as np
from scipy.optimize import least_squares
meta={json.load(open(f))['asset']:json.load(open(f)) for f in glob.glob('db2/photos/*.json')}
K=np.load('K2.npy'); dist=np.load('dist2.npy')
D=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
pr=cv2.aruco.DetectorParameters(); pr.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_SUBPIX
det=cv2.aruco.ArucoDetector(D,pr)
VALID=set(range(100,114))|set(range(120,134))
seen=set(); obs={}   # photo -> {id: 4x2}
for f in sorted(glob.glob('batch1/*.jpg')+glob.glob('batch2/*.jpg')):
    a=os.path.basename(f)[:-4]
    if a not in meta: continue
    n=meta[a]['name']
    if n in seen: continue
    seen.add(n)
    g=cv2.imread(f,0)
    if g.shape[0]>g.shape[1]: g=cv2.rotate(g,cv2.ROTATE_90_CLOCKWISE)
    c,ids,_=det.detectMarkers(g)
    m={int(k):q[0].astype(np.float64) for q,k in zip(c,ids.flatten()) if int(k) in VALID}
    if len(m)>=2: obs[n[9:15]]=m
s=5.; SQ=np.array([[-s,s,0],[s,s,0],[s,-s,0],[-s,-s,0]],float)
def T(rv,tv): R=cv2.Rodrigues(np.asarray(rv,float))[0]; return R,np.asarray(tv,float)
def ippe(q):
    ok,rv,tv=cv2.solvePnP(SQ,q,K,dist,flags=cv2.SOLVEPNP_IPPE_SQUARE); return rv.ravel(),tv.ravel()
# incremental init with BA after each added photo
def mk_pts_x(rm): R=cv2.Rodrigues(rm[:3])[0]; return SQ@R.T+rm[3:]
def run_ba(cam,mk,loss='huber',nfev=50):
    P=list(cam); M=sorted(mk); iP={p:i for i,p in enumerate(P)}; iM={k:i for i,k in enumerate(M)}; nP=len(P)
    x0=np.concatenate([cam[p] for p in P]+[mk[k] for k in M])
    def res(x):
        out=[]
        for p in P:
            rc=x[6*iP[p]:6*iP[p]+6]
            for k,q in obs[p].items():
                if k in iM:
                    j=6*nP+6*iM[k]; pr,_=cv2.projectPoints(mk_pts_x(x[j:j+6]),rc[:3],rc[3:],K,dist); out.append((pr.reshape(-1,2)-q).ravel())
        return np.concatenate(out)
    sol=least_squares(res,x0,loss=loss,f_scale=2.0,max_nfev=nfev)
    x=sol.x
    return {p:x[6*iP[p]:6*iP[p]+6] for p in P},{k:x[6*nP+6*iM[k]:6*nP+6*iM[k]+6] for k in M},sol.fun
photos=sorted(obs,key=lambda p:-len(obs[p])); ref=photos[0]
mk={}; cam={ref:np.zeros(6)}
for k,q in obs[ref].items(): rv,tv=ippe(q); mk[k]=np.r_[rv,tv]
rejected=set()
while True:
    cand=[(len([k for k in obs[p] if k in mk]),p) for p in photos if p not in cam and p not in rejected]
    cand=[c for c in cand if c[0]>=2]
    if not cand: break
    _,p=max(cand)
    common=[k for k in obs[p] if k in mk]
    X=np.vstack([mk_pts_x(mk[k]) for k in common]); xx=np.vstack([obs[p][k] for k in common])
    ok,rv,tv,inl=cv2.solvePnPRansac(X,xx,K,dist,reprojectionError=6.0)
    if not ok or inl is None or len(inl)<8: rejected.add(p); continue
    cam[p]=np.r_[rv.ravel(),tv.ravel()]
    Rc,tc=T(rv.ravel(),tv.ravel())
    for k,q in obs[p].items():
        if k not in mk:
            r2,t2=ippe(q); Rm,tm=T(r2,t2); mk[k]=np.r_[cv2.Rodrigues(Rc.T@Rm)[0].ravel(),Rc.T@(tm-tc)]
    cam,mk,f=run_ba(cam,mk)
    print('added',p,'markers',len(mk),'rms %.2f'%np.sqrt(np.mean(f**2)))
print('not placed:',[p for p in photos if p not in cam])
cam={p:(v[:3],v[3:]) for p,v in cam.items()}; mk={k:(v[:3],v[3:]) for k,v in mk.items()}
P=[p for p in photos if p in cam]; M=sorted(mk)
print('photos used',len(P),'of',len(obs),'markers',M)
iP={p:i for i,p in enumerate(P)}; iM={k:i for i,k in enumerate(M)}
x0=np.concatenate([np.r_[cam[p][0],cam[p][1]] for p in P]+[np.r_[mk[k][0],mk[k][1]] for k in M])
nP=len(P)
fix=M[0]
def resid(x):
    out=[]
    for p in P:
        rc=x[6*iP[p]:6*iP[p]+6]
        for k,q in obs[p].items():
            if k not in iM: continue
            j=6*nP+6*iM[k]; rm=x[j:j+6]
            X=mk_pts_x(rm)
            pr,_=cv2.projectPoints(X,rc[:3],rc[3:],K,dist); out.append((pr.reshape(-1,2)-q).ravel())
    return np.concatenate(out)
r0=resid(x0); print('init rms px %.2f'%np.sqrt(np.mean(r0**2)))
sol=least_squares(resid,x0,loss='huber',f_scale=2.0,x_scale='jac',max_nfev=200)
r=sol.fun; print('BA rms px %.2f, median abs %.2f'%(np.sqrt(np.mean(r**2)),np.median(np.abs(r))))
# per photo rms
x=sol.x
for p in P:
    rc=x[6*iP[p]:6*iP[p]+6]; e=[]
    for k,q in obs[p].items():
        j=6*nP+6*iM[k]; pr,_=cv2.projectPoints(mk_pts_x(x[j:j+6]),rc[:3],rc[3:],K,dist); e.append(pr.reshape(-1,2)-q)
    e=np.vstack(e); rr=np.sqrt((e**2).sum(1).mean())
    if rr>3: print('  high residual',p,'%.1f px'%rr, len(obs[p]))
C={k:x[6*nP+6*iM[k]+3:6*nP+6*iM[k]+6] for k in M}
N={k:cv2.Rodrigues(x[6*nP+6*iM[k]:6*nP+6*iM[k]+3])[0][:,2] for k in M}
np.save('markers3d.npy',{'C':C,'N':N,'x':x,'P':P,'M':M},allow_pickle=True)
# adjacent spacing check (nominal 14 mm along band)
for lo in (100,120):
    print('spacing', lo, [ (k,round(float(np.linalg.norm(C[k+1]-C[k])),1)) for k in range(lo,lo+13) if k in C and k+1 in C])
