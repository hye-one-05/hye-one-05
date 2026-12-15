/* Pixel hints are heuristics, not product detection or a readability guarantee. */
(function(root){
 'use strict';
 function measure(pixels,width,height,previous){
  const gray=new Uint8Array(width*height);let sum=0,squares=0,diff=0,lap=0;
  for(let i=0;i<gray.length;i++){const v=Math.round(.299*pixels[i*4]+.587*pixels[i*4+1]+.114*pixels[i*4+2]);gray[i]=v;sum+=v;squares+=v*v;if(previous?.length===gray.length)diff+=Math.abs(v-previous[i]);}
  const mean=sum/gray.length,variance=squares/gray.length-mean*mean,motion=previous?diff/gray.length:0;
  for(let y=1;y<height-1;y++)for(let x=1;x<width-1;x++){const i=y*width+x,v=4*gray[i]-gray[i-1]-gray[i+1]-gray[i-width]-gray[i+width];lap+=v*v;}
  const sharpness=lap/Math.max(1,(width-2)*(height-2));
  let code='steady',message='상품의 글자 면을 가운데 비추고 잠시 고정해 주세요.';
  if(mean<35){code='dark';message='화면이 어두워요. 조명이 있는 곳으로 옮기고 손으로 카메라를 가리지 않았는지 확인해 주세요.';}
  else if(mean>238){code='bright';message='화면이 너무 밝아요. 빛이 직접 비치지 않도록 상품을 조금 기울여 주세요.';}
  else if(motion>12){code='motion';message='화면이 움직이고 있어요. 상품과 카메라를 잠시 고정해 주세요.';}
  else if(variance<140||sharpness<25){code='unclear';message='글자 윤곽을 확인하기 어려워요. 글자 면을 카메라와 평행하게 놓고 거리를 조금 바꾼 뒤 고정해 주세요.';}
  return {gray,code,message,ready:code==='steady',mean,variance,motion,sharpness};
 }
 root.EyesCameraQuality={measure};
 if(typeof module!=='undefined')module.exports={measure};
})(typeof window==='undefined'?globalThis:window);
