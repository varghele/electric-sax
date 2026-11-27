import cv2, json, glob, os, numpy as np
meta={json.load(open(f))['asset']:json.load(open(f)) for f in glob.glob('db2/photos/*.json')}
files=[f for f in glob.glob('batch1/*.jpg')+glob.glob('batch2/*.jpg') if os.path.basename(f)[:-4] in meta]
D=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
det=cv2.aruco.ArucoDetector(D,cv2.aruco.DetectorParameters())
board=cv2.aruco.CharucoBoard((7,5),15.0,11.0,D); cdet=cv2.aruco.CharucoDetector(board)
recs=[]; objs=[]; imgs=[]
for f in files:
    g=cv2.imread(f,0)
    if g.shape[0]>g.shape[1]: g=cv2.rotate(g,cv2.ROTATE_90_CLOCKWISE)
    n=meta[os.path.basename(f)[:-4]]['name'][9:15]
    cc,ci,_,_=cdet.detectBoard(g)
    if ci is not None and len(ci)>=12:
        o,i=board.matchImagePoints(cc,ci); objs.append(o); imgs.append(i)
    c,ids,_=det.detectMarkers(g)
    recs.append((n,[(int(k),q[0]) for q,k in zip(c,ids.flatten()) if 100<=k<=133]))
K0=np.array([[3000.,0,2000],[0,3000,1126],[0,0,1]])
fl=cv2.CALIB_USE_INTRINSIC_GUESS|cv2.CALIB_FIX_PRINCIPAL_POINT|cv2.CALIB_FIX_ASPECT_RATIO|cv2.CALIB_ZERO_TANGENT_DIST|cv2.CALIB_FIX_K3
rms,K,dist,_,_=cv2.calibrateCamera(objs,imgs,(4000,2252),K0,None,flags=fl)
print('views',len(objs),'rms %.3f f %.1f'%(rms,K[0,0]),dist.ravel()[:2].round(4))
np.save('K2.npy',K); np.save('dist2.npy',dist)
s=10.; obj=np.array([[-s/2,s/2,0],[s/2,s/2,0],[s/2,-s/2,0],[-s/2,-s/2,0]],np.float32)
for n,ms in sorted(recs):
    P={}
    for k,q in ms:
        ok,rv,tv=cv2.solvePnP(obj,q.astype(np.float32),K,dist,flags=cv2.SOLVEPNP_IPPE_SQUARE); P[k]=tv.ravel()
    A=[P[k] for k in P if k<120]; B=[P[k] for k in P if k>=120]
    if A and B: print(n,len(A),len(B),'%.1f'%np.linalg.norm(np.mean(A,0)-np.mean(B,0)))
print('--- circle fits (marker centres, 3D) ---')
def circ(Ps):
    X=np.array(Ps); c=X.mean(0); u,s,vt=np.linalg.svd(X-c); nrm=vt[2]
    Y=(X-c)@vt[:2].T
    A=np.c_[2*Y,np.ones(len(Y))]; b=(Y**2).sum(1); x=np.linalg.lstsq(A,b,rcond=None)[0]
    return np.sqrt(x[2]+x[0]**2+x[1]**2), s[2]
for n,ms in sorted(recs):
    P={}
    for k,q in ms:
        ok,rv,tv=cv2.solvePnP(obj,q.astype(np.float32),K,dist,flags=cv2.SOLVEPNP_IPPE_SQUARE); P[k]=tv.ravel()
    for lo,hi in ((100,113),(120,133)):
        ks=sorted(k for k in P if lo<=k<=hi)
        if len(ks)>=5:
            r,res=circ([P[k] for k in ks]); print(n,ks,'R %.1f -> perimeter at marker centres %.0f mm'%(r,2*np.pi*r))
