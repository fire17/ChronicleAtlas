'use strict';
// Only the loopback service includes this adapter, never file-opened snapshots or Android.
window.AtlasClip=async function(anchor,word,signal,overlap){
  const response=await fetch('./clip',{
    method:'POST',mode:'same-origin',cache:'no-store',redirect:'error',
    credentials:'omit',referrer:'',referrerPolicy:'same-origin',signal,
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({anchor,word,overlap})
  });
  if(!response.ok||response.headers.get('Content-Type')!=='audio/wav')throw Error();
  const clip=await response.blob();
  if(clip.size<=44||clip.size>704044)throw Error();
  return clip;
};
