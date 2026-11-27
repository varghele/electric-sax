import numpy as np
d=np.load('markers3d.npy',allow_pickle=True).item(); C=d['C']; N=d['N']
def ringfit(ks):
    X=np.array([C[k] for k in ks]); c=X.mean(0); u,s,vt=np.linalg.svd(X-c); n=vt[2]
    Y=(X-c)@vt[:2].T; A=np.c_[2*Y,np.ones(len(Y))]; b=(Y**2).sum(1); z=np.linalg.lstsq(A,b,rcond=None)[0]
    cen=c+z[0]*vt[0]+z[1]*vt[1]; R=np.sqrt(z[2]+z[0]**2+z[1]**2)
    return cen,n,R,X
A=[k for k in C if k<120]; B=[k for k in C if k>=120]
ca,na,Ra,XA=ringfit(A); cb,nb,Rb,XB=ringfit(B)
ax=(cb-ca)/np.linalg.norm(cb-ca)
if na@ax<0: na=-na
if nb@ax<0: nb=-nb
print('ring radius at marker centres: A %.1f  B %.1f mm'%(Ra,Rb))
print('centre-to-centre along axis %.1f mm'%np.linalg.norm(cb-ca))
print('tilt of ring plane vs axis: A %.1f deg  B %.1f deg'%(np.degrees(np.arccos(na@ax)),np.degrees(np.arccos(nb@ax))))
# per-marker: s along axis and radius from axis, angle
e1=np.cross(ax,[0,0,1.]); e1/=np.linalg.norm(e1); e2=np.cross(ax,e1)
def info(k,c0):
    v=C[k]-ca; s=v@ax; r=v-s*ax; return s,np.linalg.norm(r),np.degrees(np.arctan2(r@e2,r@e1))
for ks in (sorted(A),sorted(B)):
    rows=[(k,)+tuple(round(float(x),1) for x in info(k,ca)) for k in ks]
    for r in rows: print('  id %d  s %.1f  r %.1f  ang %.1f'%r)
# angular span vs scale length -> perimeter estimate
for ks,name in ((sorted(A),'A'),(sorted(B),'B')):
    angs=np.unwrap(np.radians([info(k,ca)[2] for k in ks]))
    uu=np.array([8+14*(k-(100 if k<120 else 120)) for k in ks])
    p=np.polyfit(uu,angs,1); per=2*np.pi/abs(p[0])
    print(name,'span %.0f deg over u %d..%d mm -> band length per full turn %.0f mm'%(np.degrees(abs(angs[-1]-angs[0])),uu[0],uu[-1],per))
# marker normal vs radial (how flat it sits)
