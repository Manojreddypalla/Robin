import {useEffect,useRef,useState} from 'react';
import {getDocument,GlobalWorkerOptions,TextLayer,type PDFDocumentProxy,type RenderTask} from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import 'pdfjs-dist/web/pdf_viewer.css';
GlobalWorkerOptions.workerSrc=workerUrl;

export type PageProof={page:number;boxes:number[][];geometry:{width:number;height:number;rotation:number}|null};
export function PdfReader({documentId,proof}:{documentId:string;proof:PageProof|null}){
 const [pdf,setPdf]=useState<PDFDocumentProxy|null>(null),[pageNumber,setPageNumber]=useState(1),[zoom,setZoom]=useState(1),[error,setError]=useState(''),[ready,setReady]=useState(false),[dimensions,setDimensions]=useState({width:0,height:0,scale:1}),[width,setWidth]=useState(600);
 const canvasRef=useRef<HTMLCanvasElement>(null),textRef=useRef<HTMLDivElement>(null),scrollRef=useRef<HTMLDivElement>(null);
 useEffect(()=>{const host=scrollRef.current;if(!host)return;const observer=new ResizeObserver(entries=>setWidth(Math.max(160,entries[0].contentRect.width-32)));observer.observe(host);return()=>observer.disconnect();},[]);
 useEffect(()=>{setPdf(null);setError('');setPageNumber(1);const task=getDocument({url:`/api/library/${documentId}/original`});let active=true;task.promise.then(doc=>{if(active)setPdf(doc);}).catch(e=>{if(active)setError(String(e));});return()=>{active=false;void task.destroy();};},[documentId]);
 useEffect(()=>{if(proof)setPageNumber(proof.page);},[proof]);
 useEffect(()=>{
  if(!pdf||!canvasRef.current||!textRef.current)return;
  let disposed=false,render:RenderTask|undefined,layer:TextLayer|undefined;setReady(false);
  const paint=async()=>{const page=await pdf.getPage(pageNumber);if(disposed)return;const base=page.getViewport({scale:1});const viewport=page.getViewport({scale:Math.min(width/base.width,2)*zoom});const canvas=canvasRef.current!;const text=textRef.current!;const pixelRatio=window.devicePixelRatio||1;
   canvas.width=Math.floor(viewport.width*pixelRatio);canvas.height=Math.floor(viewport.height*pixelRatio);canvas.style.width=`${viewport.width}px`;canvas.style.height=`${viewport.height}px`;
   text.replaceChildren();text.style.setProperty('--scale-factor',String(viewport.scale));text.style.setProperty('--total-scale-factor',String(viewport.scale));
   setDimensions({width:viewport.width,height:viewport.height,scale:viewport.scale});
   render=page.render({canvas,viewport,transform:pixelRatio===1?undefined:[pixelRatio,0,0,pixelRatio,0,0]});await render.promise;if(disposed)return;
   const content=await page.getTextContent();if(disposed)return;layer=new TextLayer({textContentSource:content,container:text,viewport});await layer.render();if(!disposed)setReady(true);
  };
  paint().catch(e=>{if(!disposed&&e.name!=='RenderingCancelledException')setError(String(e));});
  return()=>{disposed=true;render?.cancel();layer?.cancel();};
 },[pdf,pageNumber,zoom,width]);
 const boxes=proof&&proof.page===pageNumber&&proof.geometry?.rotation===0?proof.boxes:[];
 return <><div className="pdf-toolbar"><button aria-label="Previous page" disabled={pageNumber<=1} onClick={()=>setPageNumber(p=>p-1)}>←</button><label>Page <input aria-label="Page number" type="number" min={1} max={pdf?.numPages||1} value={pageNumber} onChange={e=>{const value=Number(e.target.value);if(value>=1&&value<=(pdf?.numPages||1))setPageNumber(value);}}/> / {pdf?.numPages||'…'}</label><button aria-label="Next page" disabled={!pdf||pageNumber>=pdf.numPages} onClick={()=>setPageNumber(p=>p+1)}>→</button><select aria-label="Reader zoom" value={zoom} onChange={e=>setZoom(Number(e.target.value))}><option value={1}>Fit width</option><option value={1.25}>125%</option><option value={1.5}>150%</option></select></div>{error&&<div role="alert" className="error">{error}</div>}<div className="pdf-scroll" ref={scrollRef}><div className="pdf-page" data-rendered={ready} style={{width:dimensions.width||undefined,height:dimensions.height||undefined}}><canvas ref={canvasRef} aria-label={`PDF page ${pageNumber}`}/><div ref={textRef} className="textLayer"/>{boxes.map((box,index)=><div className="evidence-highlight" key={index} style={{left:box[0]*dimensions.scale,top:box[1]*dimensions.scale,width:(box[2]-box[0])*dimensions.scale,height:(box[3]-box[1])*dimensions.scale}}/>)}</div></div></>;
}
