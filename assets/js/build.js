(async function(){
 const view=document.querySelector("#build-view");
 const API="https://api.guildwars2.com/v2/";
 const weaponNames={5:"Axe",35:"Longbow",47:"Dagger",49:"Focus",50:"Greatsword",51:"Hammer",53:"Mace",54:"Pistol",85:"Rifle",86:"Scepter",87:"Shield",89:"Staff",90:"Sword",102:"Torch",103:"Warhorn",107:"Shortbow",265:"Spear"};
 const profByCode={1:"Guardian",2:"Warrior",3:"Engineer",4:"Ranger",5:"Thief",6:"Elementalist",7:"Mesmer",8:"Necromancer",9:"Revenant"};
 const esc=GuildBuildPortal.esc;
 // Build links carry their source so the back button returns to the right matrix.
 const requestedSource=GuildBuildPortal.qs("source");
 const source=["zerg","roaming","guildies"].includes(requestedSource)?requestedSource:"zerg";
 const backHref=`./${source}/`;
 const backLabel=source==="guildies"?"Guildies":source==="roaming"?"Roaming":"Zerg";
 const topBack=document.querySelector("#build-back");
 if(topBack){topBack.href=backHref;topBack.textContent=`← Back to ${backLabel}`;}

 async function api(path){const r=await fetch(API+path);if(!r.ok)throw new Error(`GW2 API ${r.status}`);return r.json()}
 async function optionalJson(path){try{return await GuildBuildPortal.json(path)}catch(_){return {}}}
 function decodeChat(code){
   const raw=code.replace(/^\[&|\]$/g,"");
   const bytes=Uint8Array.from(atob(raw.replace(/-/g,"+").replace(/_/g,"/")),c=>c.charCodeAt(0));
   if(bytes[0]!==13)throw new Error("Not a GW2 build-template code");
   const out={profession:profByCode[bytes[1]]||"Unknown",specs:[],palettes:[],weapons:[],pets:[],legends:[]};
   let o=2;
   for(let i=0;i<3;i++){const id=bytes[o++],bits=bytes[o++];out.specs.push({id,choices:[bits&3,(bits>>2)&3,(bits>>4)&3]})}
   for(let i=0;i<10;i++){out.palettes.push(bytes[o]|(bytes[o+1]<<8));o+=2}


   if(out.profession==="Ranger") out.pets=[bytes[o],bytes[o+1],bytes[o+2],bytes[o+3]];
   if(out.profession==="Revenant") out.legends=[bytes[o],bytes[o+1],bytes[o+2],bytes[o+3]];
   o+=16;
   if(o<bytes.length){const n=Math.min(bytes[o++]||0,8);for(let i=0;i<n&&o+1<bytes.length;i++){out.weapons.push(bytes[o]|(bytes[o+1]<<8));o+=2}}
   return out;
 }
 function traitId(spec,tier,choice){return choice?spec.major_traits?.[tier*3+choice-1]:null}
 async function renderOverview(b,sync){
   const target=document.querySelector("#native-build-overview");
   const entry=sync[b.id];
   if(!entry?.chat_code){
     target.innerHTML=`<div class="overview-state"><strong>Build overview not synced</strong><span>Run the “Sync GW2Skills build data” Action. The sync now fails visibly if GW2Skills cannot be decoded, instead of silently publishing an empty overview.</span></div>`;return;
   }
   try{
     const d=decodeChat(entry.chat_code);
     const specIds=d.specs.map(x=>x.id).filter(Boolean);
     const [specs,prof]=await Promise.all([api(`specializations?ids=${specIds.join(",")}`),api(`professions/${encodeURIComponent(d.profession)}?v=latest`)]);
     const specMap=Object.fromEntries(specs.map(x=>[x.id,x]));
     const traitIds=[]; d.specs.forEach(s=>{const sp=specMap[s.id];if(sp)s.choices.forEach((c,t)=>{const id=traitId(sp,t,c);if(id)traitIds.push(id)})});
     const paletteMap=new Map((prof.skills_by_palette||[]).map(([p,id])=>[p,id]));
     const terrestrial=[d.palettes[0],d.palettes[2],d.palettes[4],d.palettes[6],d.palettes[8]].map(x=>paletteMap.get(x)).filter(Boolean);
     const petIds=d.profession==="Ranger"?[...new Set(d.pets.filter(Boolean))]:[];
     const [traits,skills,pets]=await Promise.all([
       traitIds.length?api(`traits?ids=${traitIds.join(",")}`):[],
       terrestrial.length?api(`skills?ids=${terrestrial.join(",")}`):[],
       petIds.length?api(`pets?ids=${petIds.join(",")}`):[]
     ]);
     const tm=Object.fromEntries(traits.map(x=>[x.id,x])), sm=Object.fromEntries(skills.map(x=>[x.id,x])), pm=Object.fromEntries(pets.map(x=>[x.id,x]));
     const rows=d.specs.map(s=>{const sp=specMap[s.id];if(!sp)return "";return `<div class="trait-line"><div class="trait-line-name"><img src="${esc(sp.icon)}" alt=""><span>${esc(sp.name)}</span></div><div class="trait-picks">${s.choices.map((c,t)=>{const tr=tm[traitId(sp,t,c)];return tr?`<div class="trait-pick" title="${esc(tr.name)} — choice ${c}"><b class="trait-choice" aria-label="Choice ${c}">${c}</b><img src="${esc(tr.icon)}" alt=""><span>${esc(tr.name)}</span></div>`:`<div class="trait-pick empty">—</div>`}).join("")}</div></div>`}).join("");
     const skillSlots=[d.palettes[0],d.palettes[2],d.palettes[4],d.palettes[6],d.palettes[8]].map(p=>sm[paletteMap.get(p)]).filter(Boolean);
     const skillHtml=skillSlots.map((s,i)=>`<div class="skill-pick"><img src="${esc(s.icon)}" alt=""><span>${esc(s.name)}</span><small>${i===0?"Heal":i===4?"Elite":"Utility"}</small></div>`).join("");
     const petCard=(id,label)=>{const pet=pm[id];if(!pet)return "";return `<article class="pet-card"><img src="${esc(pet.icon||"")}" alt=""><div><span>${esc(label)}</span><strong>${esc(pet.name)}</strong></div></article>`};
     const petRows=d.profession==="Ranger"?[{title:"Terrestrial pets",ids:d.pets.slice(0,2)},{title:"Aquatic pets",ids:d.pets.slice(2,4)}].map(row=>({title:row.title,cards:row.ids.map((id,i)=>petCard(id,`Pet ${i+1}`)).filter(Boolean)})).filter(row=>row.cards.length):[];
     const petsHtml=petRows.length?`<section class="overview-block pet-overview"><h3>Pets</h3><div class="pet-rows">${petRows.map(row=>`<div class="pet-row"><div class="pet-row-label">${esc(row.title)}</div><div class="pet-grid">${row.cards.join("")}</div></div>`).join("")}</div></section>`:"";
     const legendNames={1:"Legendary Dragon Stance",2:"Legendary Assassin Stance",3:"Legendary Dwarf Stance",4:"Legendary Demon Stance",5:"Legendary Renegade Stance",6:"Legendary Centaur Stance",7:"Legendary Alliance Stance",8:"Legendary Entity Stance"};
     let legendIcons={};
     if(d.profession==="Revenant"&&d.legends.some(Boolean)){
       try{
         const availableLegends=await api("legends?ids=all&v=latest");
         const selectedCodes=new Set(d.legends.filter(Boolean).map(Number));
         const matchingLegends=availableLegends.filter(legend=>selectedCodes.has(Number(legend.code)));
         const skillIds=[...new Set(matchingLegends.map(legend=>legend.swap||legend.heal).filter(Boolean))];
         if(skillIds.length){
           const skillDetails=await api(`skills?ids=${skillIds.join(",")}`);
           const skillIcons=new Map(skillDetails.map(skill=>[Number(skill.id),skill.icon]));
           legendIcons=Object.fromEntries(matchingLegends.map(legend=>[Number(legend.code),skillIcons.get(Number(legend.swap||legend.heal))||""]));
         }
       }catch(error){console.warn("Revenant legend icons unavailable",error)}
     }
     const legendRows=d.profession==="Revenant"?[{title:"Terrestrial legends",ids:d.legends.slice(0,2)},{title:"Aquatic legends",ids:d.legends.slice(2,4)}].map(row=>({title:row.title,cards:row.ids.map((id,i)=>id?`<article class="pet-card mechanic-card">${legendIcons[id]?`<img src="${esc(legendIcons[id])}" alt="" loading="lazy">`:""}<div><span>Legend ${i+1}</span><strong>${esc(legendNames[id]||`Legend ${id}`)}</strong></div></article>`:"").filter(Boolean)})).filter(row=>row.cards.length):[];
     const legendsHtml=legendRows.length?`<section class="overview-block pet-overview"><h3>Legends</h3><div class="pet-rows">${legendRows.map(row=>`<div class="pet-row"><div class="pet-row-label">${esc(row.title)}</div><div class="pet-grid">${row.cards.join("")}</div></div>`).join("")}</div></section>`:"";
     const mech=entry.mechanics||null;
     // GW2Skills morph IDs are unrelated to official GW2 skill IDs.
     // Resolve official icons in one request; names remain available if API fails.
     const morphSkillIds={1533:76798,1534:76959,1535:77163,1536:76806,1538:76927,1539:77103};
     let morphIcons={};
     if(mech?.type==="morphs"&&mech.selections?.length){
       const ids=[...new Set(mech.selections.map(x=>Number(x.api_skill_id)||morphSkillIds[Number(x.id)]).filter(Boolean))];
       if(ids.length){
         try{const resolved=await api(`skills?ids=${ids.join(",")}`);
           morphIcons=Object.fromEntries(resolved.filter(x=>x.icon).map(x=>[x.id,x.icon]));
         }catch(error){console.warn("Amalgam morph icons unavailable",error)}
       }
     }

     const mechTitle=mech?.type==="familiar"?"Familiar":mech?.type==="morphs"?"Morph skills":"";
     const mechanicsHtml=mechTitle&&mech?.selections?.length?`<section class="overview-block pet-overview"><h3>${esc(mechTitle)}</h3><div class="pet-grid mechanic-grid">${mech.selections.map((x,i)=>`<article class="pet-card mechanic-card">${mech.type==="morphs"&&morphIcons[Number(x.api_skill_id)||morphSkillIds[Number(x.id)]]?`<img src="${esc(morphIcons[Number(x.api_skill_id)||morphSkillIds[Number(x.id)]])}" alt="" loading="lazy">`:mech.type==="familiar"?(x.icon?.startsWith("assets/gw2/familiars/")?`<img class="familiar-choice-icon" src="${esc(x.icon)}" alt="" loading="lazy">`:`<span class="familiar-choice-symbol" aria-hidden="true">✦</span>`):""}<div><span>${mech.type==="morphs"?`Morph ${i+1}`:"Selected familiar"}</span><strong>${esc(x.name||x.id)}</strong></div></article>`).join("")}</div></section>`:"";

     const eq=entry.equipment||{};


     const slotIcon=(slot)=>{const s=String(slot||"").toLowerCase();
       if(s.includes("head"))return "♜"; if(s.includes("shoulder"))return "◆"; if(s.includes("chest"))return "▣"; if(s.includes("hand"))return "✦"; if(s.includes("leg"))return "▥"; if(s.includes("feet"))return "⌁";
       if(s.includes("amulet"))return "◇"; if(s.includes("ring"))return "○"; if(s.includes("accessory"))return "◈"; if(s.includes("back"))return "♢"; if(s.includes("weapon"))return "⚔"; return "◆"};
     const initials=(name)=>String(name||"?").replace(/^(Superior |Relic of |Mighty |WvW )/i,"").split(/\s+/).filter(Boolean).slice(0,2).map(x=>x[0]).join("").toUpperCase();
     const iconImg=(meta,alt)=>meta?.icon?`<img class="real-item-icon" src="${esc(meta.icon)}" alt="${esc(alt||meta.name||"")}" loading="lazy">`:"";
     const gearIcon=(label,name,kind="gear",meta=null)=>`<div class="gear-icon ${esc(kind)}">${iconImg(meta,name)}${!meta?.icon?`<span class="gear-slot-mark">${esc(slotIcon(label))}</span>`:""}${name&&!meta?.icon?`<small>${esc(initials(name))}</small>`:""}</div>`;
     const upgradeChip=(value,kind)=>{const name=typeof value==="string"?value:value?.name;if(!name)return "";const meta=typeof value==="object"?value:null;return `<div class="gear-upgrade ${esc(kind)}">${meta?.icon?`<img class="upgrade-real-icon" src="${esc(meta.icon)}" alt="${esc(name)}" loading="lazy">`:`<div class="upgrade-icon">${esc(initials(name))}</div>`}<div><small>${esc(kind)}</small><strong>${esc(name)}</strong></div></div>`};
     const piece=(x,kind="gear")=>{if(kind==="weapon"&&x.empty)return `<article class="gear-card weapon-card"><div class="gear-card-main"><div class="gear-copy"><span class="gear-slot">${esc(x.slot)}</span><strong class="weapon-type">Keep Empty</strong></div></div></article>`;const type=x.weaponType||((kind==="weapon")?"Weapon type unavailable":"");return `<article class="gear-card ${kind==="weapon"?"weapon-card":""}"><div class="gear-card-main">${gearIcon(x.slot,type||x.stat,kind,x.item)}<div class="gear-copy"><span class="gear-slot">${esc(x.slot)}</span>${type?`<strong class="weapon-type">${esc(type)}</strong>`:""}<strong>${esc(x.stat||"No stat selected")}</strong></div></div>${x.rune?upgradeChip(x.rune,"Rune"):""}${(x.sigils||[]).map(v=>upgradeChip(v,"Sigil")).join("")}${(x.infusions||[]).length?`<div class="gear-infusions"><span>Infusions</span><div class="infusion-icons">${x.infusions.map(v=>upgradeChip(v,"Infusion")).join("")}</div></div>`:""}</article>`};
     const extra=(label,value,kind)=>{if(!value)return "";const name=typeof value==="string"?value:value.name;const meta=typeof value==="object"?value:null;return `<article class="gear-extra">${gearIcon(label,name,kind,meta)}<div><span>${esc(label)}</span><strong>${esc(name)}</strong></div></article>`};
     const equipmentHtml=(eq.armor?.length||eq.weapons?.length||eq.trinkets?.length||eq.relic||eq.food||eq.utility||eq.enrichment)?`<section class="overview-block equipment-overview"><div class="equipment-heading"><div><span class="eyebrow">Recommended setup</span><h3>Equipment</h3></div><span>Synced from GW2Skills</span></div>${eq.armor?.length?`<div class="gear-section"><h4>Armor</h4><div class="equipment-grid armor-grid">${eq.armor.map(x=>piece(x,"armor")).join("")}</div></div>`:""}${eq.trinkets?.length?`<div class="gear-section"><h4>Trinkets</h4><div class="equipment-grid trinket-grid">${eq.trinkets.map(x=>/amulet/i.test(x.slot||"")&&eq.relic?`<div class="trinket-amulet-stack">${piece(x,"trinket")}<article class="gear-card relic-card">${extra("Relic",eq.relic,"relic")}</article></div>`:piece(x,"trinket")).join("")}${eq.relic&&!eq.trinkets.some(x=>/amulet/i.test(x.slot||""))?`<article class="gear-card relic-card">${extra("Relic",eq.relic,"relic")}</article>`:""}</div></div>`:""}${eq.weapons?.length?(()=>{const groups=[{title:"Weapon set 1",items:eq.weapons.filter(x=>/^Weapon set 1\b/i.test(x.slot||""))},{title:"Weapon set 2",items:eq.weapons.filter(x=>/^Weapon set 2\b/i.test(x.slot||""))},{title:"Aquatic weapons",items:eq.weapons.filter(x=>/^Aquatic\b/i.test(x.slot||""))}].filter(g=>g.items.length);return `<div class="gear-section weapon-section"><h4>Weapon sets</h4><div class="weapon-rows">${groups.map(g=>`<div class="weapon-row"><div class="weapon-row-label">${esc(g.title)}</div><div class="equipment-grid weapon-grid">${g.items.map(x=>piece(x,"weapon")).join("")}</div></div>`).join("")}</div></div>`})():""}${(eq.enrichment||eq.food||eq.utility)?`<div class="gear-section"><h4>Consumables</h4><div class="equipment-extras">${extra("Enrichment",eq.enrichment,"enrichment")}${extra("Food",eq.food,"food")}${extra("Utility",eq.utility,"utility")}</div></div>`:""}</section>`:"";
     target.innerHTML=`<div class="overview-head"><div><span class="eyebrow">Decoded from GW2Skills</span><h2>Build overview</h2></div><span class="overview-source">Official GW2 template data</span></div><section class="overview-block"><h3>Specializations & traits</h3><div class="trait-lines">${rows}</div></section><section class="overview-block"><h3>Skills</h3><div class="skill-bar">${skillHtml||'<span class="muted">No terrestrial skills resolved.</span>'}</div></section>${petsHtml}${legendsHtml}${mechanicsHtml}${!mechanicsHtml&&String(b.specialization||"").toLowerCase()==="evoker"?`<section class="overview-block pet-overview"><h3>Familiar</h3><div class="overview-state"><span>Familiar choice not synced yet. Run the GW2Skills sync to identify the selected familiar.</span></div></section>`:""}${equipmentHtml}`;
   }catch(e){console.warn(e);target.innerHTML=`<div class="overview-state"><strong>Build overview unavailable</strong><span>${esc(e.message)}. You can still open the authoritative build on GW2Skills.</span></div>`}
 }
 try{
   const id=GuildBuildPortal.qs("id");
   const buildData=source==="guildies"?"data/guildies.json":source==="roaming"?"data/roaming.json":"data/builds.json";
   const [professions,builds,icons,sync,changelogData]=await Promise.all([GuildBuildPortal.json("data/professions.json"),GuildBuildPortal.json(buildData),GuildBuildPortal.gw2Icons(),optionalJson("data/gw2-build-codes.json"),optionalJson("data/build-changelogs.json")]);
   const b=builds.find(x=>x.id===id);if(!b)throw new Error(`Build "${id||""}" was not found in ${buildData}.`);
   const p=professions.find(x=>x.id===b.profession);document.title=`${b.name} · GuildBuildPortal Builds`;
   const safeGw=/^https:\/\/([a-z]{2}\.)?gw2skills\.(net|com)\//i.test(b.gw2skills||"");
   const gw2=safeGw?`<a class="button primary" href="${esc(b.gw2skills)}" target="_blank" rel="noopener noreferrer">Open full build on GW2Skills ↗</a>`:`<span class="button disabled">GW2Skills link not added</span>`;
   const changelogEntries=changelogData?.history?.[`${source}:${b.id}`]||[];
   const dateLabel=(value)=>{const date=new Date(`${value}T00:00:00Z`);return Number.isNaN(date.getTime())?String(value||"Update"):new Intl.DateTimeFormat(undefined,{year:"numeric",month:"short",day:"numeric",timeZone:"UTC"}).format(date)};
   const changelogHtml=changelogEntries.length?`<section class="build-changelog" aria-labelledby="build-changelog-heading"><div class="changelog-heading"><div><span class="eyebrow">Build history</span><h2 id="build-changelog-heading">What changed</h2></div><span class="changelog-count">${changelogEntries.length} update${changelogEntries.length===1?"":"s"}</span></div><div class="changelog-list">${[...changelogEntries].reverse().map(entry=>`<article class="changelog-entry"><h3>${esc(dateLabel(entry.date))}</h3><ul>${(entry.changes||[]).map(change=>`<li><strong>${esc(change.field||"Build data")}</strong><span class="changelog-diff"><del>${esc(change.before??"—")}</del><span aria-hidden="true">→</span><ins>${esc(change.after??"—")}</ins></span></li>`).join("")}</ul></article>`).join("")}</div></section>`:`<section class="build-changelog changelog-empty"><div><span class="eyebrow">Build history</span><h2>What changed</h2></div><p>No recorded updates yet. Changes will appear here after the next published build update.</p></section>`;
   view.innerHTML=`<div class="build-kicker"><span class="tag">${esc(p?.name||b.profession)}</span><span class="tag">${esc(b.specialization||"")}</span><span class="tag">${esc(b.category)}</span></div><div class="build-title-row">${GuildBuildPortal.iconForBuild(b,icons)?`<img class="build-title-icon" src="${esc(GuildBuildPortal.iconForBuild(b,icons))}" alt="">`:``}<h1>${esc(b.name)}</h1></div><p class="build-summary">${esc(b.description||"")}</p><p class="build-meta">${esc(b.status||"")} ${b.updated?`· Updated ${esc(b.updated)}`:""}</p><div class="build-source-actions">${gw2}</div><div class="build-content-columns"><div id="native-build-overview" class="native-build-overview"><div class="overview-state">Loading build overview…</div></div><aside class="build-advice-panel" aria-labelledby="build-advice-heading"><h2 id="build-advice-heading">Piixels notes of advice</h2><div class="notes">${esc(b.notes||"No notes of advice yet.")}</div></aside></div>${changelogHtml}<div class="build-actions"><a class="button ghost" href="${backHref}">Back to ${backLabel}</a></div>`;
   renderOverview(b,sync);
 }catch(err){console.error(err);view.innerHTML=`<div class="data-error"><strong>Build could not be loaded.</strong><span>${esc(err.message)}</span><a class="button ghost" href="${backHref}">Back to ${backLabel}</a></div>`}
})();
