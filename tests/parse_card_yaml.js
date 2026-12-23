function parseCardYaml(text){
  const lines=text.split('\n').filter(l=>l.trim()&&!/^\s*#/.test(l)).map(l=>({ind:l.match(/^ */)[0].length,t:l.trim()}));
  let i=0;
  const sc=s=>JSON.parse(s);
  const keyOf=s=>{if(s[0]==='"'){const m=s.match(/^("(?:[^"\\]|\\.)*"):(.*)$/);return [JSON.parse(m[1]),m[2].trim()];}const k=s.indexOf(':');return [s.slice(0,k),s.slice(k+1).trim()];};
  function block(ind){ return lines[i].t.startsWith('-')&&(lines[i].t==='-'||lines[i].t.startsWith('- ')) ? list(ind) : map(ind); }
  function map(ind,first){const o={};
    if(first!==undefined){const [k,v]=keyOf(first); o[k]= v===''? (i++, block(lines[i].ind)) : (i++, sc(v));}
    while(i<lines.length&&lines[i].ind===ind&&!lines[i].t.startsWith('- ')&&lines[i].t!=='-'){const [k,v]=keyOf(lines[i].t); if(v===''){i++; o[k]=block(lines[i].ind);} else {o[k]=sc(v); i++;}}
    return o;}
  function list(ind){const a=[];
    while(i<lines.length&&lines[i].ind===ind&&(lines[i].t==='-'||lines[i].t.startsWith('- '))){
      const rest=lines[i].t==='-'?'':lines[i].t.slice(2);
      if(rest===''){i++; a.push(block(lines[i].ind));}
      else if(/^("(?:[^"\\]|\\.)*"|[A-Za-z_][A-Za-z0-9_]*):(\s|$)/.test(rest)){ lines[i]={ind:ind+2,t:rest}; a.push(map(ind+2)); }
      else {a.push(sc(rest)); i++;}
    }
    return a;}
  i=0; return block(lines[0].ind);
}
if(typeof module!=='undefined') module.exports=parseCardYaml;
