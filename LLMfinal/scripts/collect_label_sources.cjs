// Preserve only images actually returned by the anonymous official-shop page.
// Browser use handles the public site's lazy image loading; no login/TLS bypass.
const fs=require('node:fs');const path=require('node:path');const crypto=require('node:crypto');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const root=path.resolve(__dirname,'..'),dir=path.join(root,'data/raw/official_labels');fs.mkdirSync(dir,{recursive:true});
const products=[
 ['L001',563,'protein_bar','development'],['L002',1020,'protein_bar','development'],
 ['L003',403,'protein_drink','development'],['L004',611,'energy_bar','evaluation'],
 ['L005',200,'protein_chip','evaluation'],['L006',399,'protein_powder','evaluation'],
 ['L007',1041,'granola','evaluation']
];
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});const records=[];
 try{for(const [id,productNo,family,split] of products){
  const page=await browser.newPage({viewport:{width:1440,height:1000}});const jobs=[],assets=new Map();
  const sourceUrl=`https://dryoumall.com/product/detail.html?product_no=${productNo}`;
  page.on('response',response=>{
   if(response.status()===200&&response.url().includes('/web/upload/NNEditor/')){
    jobs.push((async()=>{
     const url=response.url();if(assets.has(url))return;
     const data=await response.body(),sha=crypto.createHash('sha256').update(data).digest('hex');
     const filename=`${id}_${sha.slice(0,12)}${path.extname(new URL(url).pathname)}`;
     fs.writeFileSync(path.join(dir,filename),data);
     assets.set(url,{source_url:url,path:`data/raw/official_labels/${filename}`,sha256:sha,bytes:data.length,content_type:response.headers()['content-type']});
    })().catch(error=>console.log('ASSET_ERROR',id,error.message)));
   }
  });
  try{
   const response=await page.goto(sourceUrl,{waitUntil:'domcontentloaded',timeout:45000});
   await page.waitForTimeout(2500);
   const sourceTags=await page.locator('img[ec-data-src*="NNEditor"],img[src*="NNEditor"]').evaluateAll(xs=>xs.map(x=>x.outerHTML));
   for(const fraction of [.25,.5,.75]){await page.evaluate(f=>scrollTo(0,document.body.scrollHeight*f),fraction);await page.waitForTimeout(800);}
   await page.waitForTimeout(2500);await Promise.all(jobs);
   const dimensions=await page.locator('img').evaluateAll(xs=>xs.filter(x=>x.currentSrc.includes('NNEditor')).map(x=>({source_url:x.currentSrc,width:x.naturalWidth,height:x.naturalHeight})));
   const byUrl=new Map(dimensions.map(x=>[x.source_url,x]));
   const row={id,product_no:productNo,family,split,source_url:sourceUrl,title:await page.title(),retrieved_at:new Date().toISOString(),http_status:response.status(),
    source_type:'official_manufacturer_label_detail_image',source_markup:sourceTags,
    assets:[...assets.values()].map(x=>({...x,...byUrl.get(x.source_url)})),
    copyright:'Orion / Dr.You official shop. Local research copy; redistribution permission not established.',
    user_review_status:'pending',human_gold:false};
   records.push(row);fs.writeFileSync(path.join(root,'data/manifests/label_source_probe.json'),JSON.stringify(records,null,2));
   console.log(id,'assets='+row.assets.length,row.title);
  }catch(error){console.log('PAGE_ERROR',id,error.message);throw error;}
  finally{await page.close();}
 }}finally{await browser.close();}
})().catch(error=>{console.error(error.message);process.exitCode=1;});
