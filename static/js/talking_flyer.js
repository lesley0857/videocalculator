(() => {
  const root = document.getElementById('talking-flyer-calculator');
  if (!root) return;
  const $ = (id) => document.getElementById(id);
  let toolsData = JSON.parse($('tf-tools-data')?.textContent || '[]').filter((tool)=>!isExcludedCatalogueTool(tool));
  const excludedToolNames = new Set([
    'claude api scriptwriting',
    'canva visual suite',
    'pexels stock photos & videos'
  ]);
  const isExcludedCatalogueTool = (tool) => {
    const name = String(tool?.name || tool?.model || '').trim().toLowerCase();
    const slug = String(tool?.slug || '').trim().toLowerCase();
    const offering = String(tool?.offering_name || tool?.offering || '').trim().toLowerCase();
    const provider = String(tool?.provider || '').trim().toLowerCase();
    const service = String(tool?.service || '').trim().toLowerCase();
    return excludedToolNames.has(name)
      || excludedToolNames.has(offering)
      || excludedToolNames.has(service)
      || provider === 'canva'
      || provider === 'pexels'
      || slug === 'claude-api-scriptwriting'
      || slug === 'canva-visual-editor'
      || slug === 'pexels-stock-assets';
  };
  const overheadData = JSON.parse($('tf-overheads-data')?.textContent || '[]');
  const starting = JSON.parse($('tf-starting-data')?.textContent || 'null');
  const workflow = window.ProductionWorkflow?.instance();
  const state = { step: 0, plan: null, planIsDraft: false, narration: null, groups: new Map(), services: [], overheads: [], result: null, payload: null, busy: false };
  const voiceOutputWorkflows=new Set(['audio-to-audio','text-to-speech','speech-generation','audio-generation']);
  const isVoiceOutputModel=model=>(model.workflows||[]).some(item=>voiceOutputWorkflows.has(item.slug));
  const hasValidClipPlan=()=>Array.isArray(state.plan?.clips)&&state.plan.clips.length>=1&&state.plan.clips.length<=100;
  function selectedGroups() { return [...state.groups.values()].filter((group) => group.model); }
  const requirementState = {characters:[],scenes:[],voices:[],assets:[],audio:[],catalogue_selections:{},confirmed:false,ready:false,saving:false,dirty:false};
  const requirementFields = {
    characters:[['name','Character name','text'],['description','Short description','textarea'],['speaks','Speaking character?','checkbox'],['scene_names','Scenes (names, comma separated)','text'],['existing_asset','Visual asset already exists?','checkbox']],
    scenes:[['name','Scene name or number','text'],['description','Scene description','textarea'],['location','Location or environment','text'],['asset_names','Products and visual assets (comma separated)','text']],
    voices:[['name','Voice name or label','text'],['kind','Requirement','select:narration,character-dialogue'],['method','Source','select:existing-recording,new-text-to-speech,voice-conversion,other'],['character_name','Associated character (optional)','text'],['description','Voice description','textarea'],['language','Language','text'],['accent','Accent','text'],['notes','Notes','textarea']],
    assets:[['name','Asset name','text'],['category','Category','select:human-character,non-human-character-or-mascot,product,object-or-prop,environment-or-background,scene-image,reference-image,other'],['description','Description','textarea'],['exists_already','Already exists?','checkbox'],['shared','Shared across scenes?','checkbox'],['scene_names','Associated scenes (comma separated)','text']],
    audio:[['name','Audio requirement name','text'],['kind','Type','select:background-music,sound-effect,ambient-audio,other'],['description','Description','textarea'],['exists_already','Audio already exists?','checkbox'],['duration_seconds','Required duration in seconds (optional)','number'],['scene_names','Associated scenes (comma separated)','text'],['notes','Notes','textarea']]
  };
  const reqStatus=(text,kind='')=>{const el=$('tf-requirements-status');if(el){el.textContent=text;el.dataset.kind=kind;}};
  const renderSharedRequirements=()=>{const target=$('tf-shared-requirements-content');if(!target)return;const sets=[['Characters',requirementState.characters],['Scenes',requirementState.scenes],['Voices',requirementState.voices],['Visual assets',requirementState.assets],['Music and sound',requirementState.audio]];target.innerHTML=sets.map(([label,items])=>`<section><h3>${label}</h3>${items.length?`<ul>${items.map(item=>`<li><strong>${safe(item.name||'Unnamed')}</strong>${item.description?` — ${safe(item.description)}`:''}${item.shared?' · shared':''}${item.variation_of?` · variation of ${safe(item.variation_of)}`:''}</li>`).join('')}</ul>`:'<p class="tf-help">None identified.</p>'}</section>`).join('');};
  const markRequirementsChanged=()=>{requirementState.confirmed=false;if($('tf-requirements-confirmed'))$('tf-requirements-confirmed').checked=false;renderSharedRequirements();persistRequirements();invalidateEstimate();queueScriptComparison();};
  const attachItemComparison=(card,module,item)=>{
    const stages={assets:'image_visual_assets',voices:'voice_audio_production',audio:'voice_audio_production'};
    const stage=stages[module]; if(!stage)return;
    const key=`${module}:${item.id}`; let selected=requirementState.catalogue_selections[key];
    const box=document.createElement('section'); box.className='tf-item-catalogue';
    box.dataset.requirementKey=key;
    let tokenEstimatePanel=null;
    const assetControls=module==='assets'?`
      <div class="tf-requirement-fields tf-asset-cost-controls">
        <label>Sourcing method
          <select data-asset-sourcing>
            <option value="existing_asset">Existing/user-supplied asset</option>
            <option value="ai_generated">AI-generated image</option>
            <option value="stock">Stock or licensed asset</option>
            <option value="custom_design">Custom design or illustration</option>
            <option value="manual">Manual or in-house creation</option>
            <option value="other">Other documented method</option>
          </select>
        </label>
        <label>Required outputs
          <input type="number" min="1" max="1000" step="1" value="${safe(selected?.assumptions?.quantity||1)}" data-asset-quantity>
        </label>
        <label>Scene-specific variations
          <input type="number" min="0" max="1000" step="1" value="${safe(selected?.assumptions?.total_variations||0)}" data-asset-variations>
        </label>
        <label>Quality
          <input type="text" maxlength="40" value="${safe(selected?.assumptions?.requested_configuration?.quality||'standard')}" data-asset-quality>
        </label>
        <label>Resolution
          <input type="text" maxlength="40" value="${safe(selected?.assumptions?.requested_configuration?.resolution||'1024x1024')}" data-asset-resolution>
        </label>
        <label>Aspect ratio
          <input type="text" maxlength="40" value="${safe(selected?.assumptions?.requested_configuration?.aspect_ratio||'1:1')}" data-asset-aspect-ratio>
        </label>
      </div>
      <div class="tf-requirement-fields" data-image-token-estimates hidden>
        <label>Estimated text-input tokens per output
          <input type="number" min="0" max="1000000000" step="1" value="${safe(selected?.assumptions?.formula_quantities&&selected?.assumptions?.billable_quantity?Number(selected.assumptions.formula_quantities.text_input_tokens||0)/Number(selected.assumptions.billable_quantity):'')}" data-image-token-key="text_input_tokens">
        </label>
        <label>Estimated image-input tokens per output (optional)
          <input type="number" min="0" max="1000000000" step="1" value="${safe(selected?.assumptions?.formula_quantities&&selected?.assumptions?.billable_quantity?Number(selected.assumptions.formula_quantities.image_input_tokens||0)/Number(selected.assumptions.billable_quantity):'')}" data-image-token-key="image_input_tokens">
        </label>
        <label>Estimated image-output tokens per output
          <input type="number" min="0" max="1000000000" step="1" value="${safe(selected?.assumptions?.formula_quantities&&selected?.assumptions?.billable_quantity?Number(selected.assumptions.formula_quantities.image_output_tokens||0)/Number(selected.assumptions.billable_quantity):'')}" data-image-token-key="image_output_tokens">
        </label>
        <p class="tf-help">These are user-estimated usage assumptions, not a provider-guaranteed per-image rate. Enter them to calculate GPT Image pricing; estimates are multiplied by outputs and variations.</p>
      </div>`:'';
    box.innerHTML=`${assetControls}<button type="button" class="tf-button tf-button-small" data-compare>Compare catalogue options</button><p class="tf-help" data-current-selection>${selected?`Selected: ${safe(selected.label||'catalogue option')}`:'No catalogue option selected for this item.'}</p><div data-comparison-results hidden></div>`;
    if(module==='assets'){
      const sourcing=box.querySelector('[data-asset-sourcing]');
      sourcing.value=selected?.assumptions?.sourcing_method|| (item.exists_already?'existing_asset':'ai_generated');
      tokenEstimatePanel=box.querySelector('[data-image-token-estimates]');
      const updateTokenEstimateVisibility=()=>{tokenEstimatePanel.hidden=sourcing.value!=='ai_generated';};
      updateTokenEstimateVisibility();
      const saveAssetAssumptions=()=>{
        const keySelection=requirementState.catalogue_selections[key];
        if(!keySelection)return;
        const quantity=Number(box.querySelector('[data-asset-quantity]').value||0);
        const variations=Number(box.querySelector('[data-asset-variations]').value||0);
        const discardSelection=(text)=>{
          delete requirementState.catalogue_selections[key];selected=null;
          box.querySelector('[data-current-selection]').textContent=text;
          persistRequirements();invalidateEstimate();
        };
        if(!Number.isInteger(quantity)||quantity<1||!Number.isInteger(variations)||variations<0||quantity+variations>1000){
          discardSelection('Enter whole-number output and variation quantities with a total of 1–1,000.');
          return;
        }
        const requestedConfiguration={
          quality:box.querySelector('[data-asset-quality]').value.trim(),
          resolution:box.querySelector('[data-asset-resolution]').value.trim(),
          aspect_ratio:box.querySelector('[data-asset-aspect-ratio]').value.trim()
        };
        if(Object.values(requestedConfiguration).some(value=>!value||value.length>40)){
          discardSelection('Enter a quality, resolution, and aspect ratio to compare prices.');
          return;
        }
        const selectedConfiguration=keySelection.configuration||{};
        if((keySelection.assumptions?.sourcing_method&&keySelection.assumptions.sourcing_method!==sourcing.value)||
            Object.entries(selectedConfiguration).some(([name,value])=>String(requestedConfiguration[name]||'').toLowerCase()!==String(value).toLowerCase())){
          discardSelection('The selected provider price no longer matches these asset requirements. Compare options again.');
          return;
        }
        keySelection.assumptions={...(keySelection.assumptions||{}),
          quantity:String(quantity), billable_quantity:String(quantity+variations),
          billing_unit:keySelection.assumptions?.billing_unit||'image', quantity_source:'user_estimate',
          sourcing_method:sourcing.value,total_variations:String(variations),requested_configuration:requestedConfiguration};
        if(keySelection.assumptions.formula_quantities_source==='user_estimate'){
          const tokenQuantities=Object.fromEntries([...tokenEstimatePanel.querySelectorAll('[data-image-token-key]')]
            .filter(input=>input.value!=='').map(input=>[input.dataset.imageTokenKey,String(Number(input.value)* (quantity+variations))]));
          keySelection.assumptions.formula_quantities=tokenQuantities;
        }
        persistRequirements();invalidateEstimate();
      };
      sourcing.addEventListener('change',()=>{
        item.exists_already=sourcing.value==='existing_asset';
        updateTokenEstimateVisibility();
        const existingCheckbox=card.querySelector('[data-field="exists_already"]');
        if(existingCheckbox)existingCheckbox.checked=item.exists_already;
        markRequirementsChanged();
        saveAssetAssumptions();
      });
      box.querySelector('[data-asset-quantity]').addEventListener('change',saveAssetAssumptions);
      box.querySelector('[data-asset-variations]').addEventListener('change',saveAssetAssumptions);
      box.querySelectorAll('[data-asset-quality],[data-asset-resolution],[data-asset-aspect-ratio]').forEach(input=>input.addEventListener('change',saveAssetAssumptions));
      tokenEstimatePanel.querySelectorAll('[data-image-token-key]').forEach(input=>input.addEventListener('change',saveAssetAssumptions));
    }
    card.append(box);
    box.querySelector('[data-compare]').addEventListener('click',async()=>{
      const target=box.querySelector('[data-comparison-results]'); target.hidden=false; target.textContent='Loading current catalogue options…';
      try{
        if(module==='assets'){
          const sourcingMethod=box.querySelector('[data-asset-sourcing]').value;
          if(!['ai_generated','stock','custom_design'].includes(sourcingMethod)){
            target.innerHTML=`<p class="tf-note">${sourcingMethod==='existing_asset'?'Existing assets are costed without a new provider charge.':'No reliable catalogue total is available for this sourcing method; add a documented project expense if applicable.'}</p>`;
            return;
          }
          const quantity=Number(box.querySelector('[data-asset-quantity]').value);
          const variations=Number(box.querySelector('[data-asset-variations]').value);
          const requestedConfiguration={
            quality:box.querySelector('[data-asset-quality]').value.trim(),
            resolution:box.querySelector('[data-asset-resolution]').value.trim(),
            aspect_ratio:box.querySelector('[data-asset-aspect-ratio]').value.trim()
          };
          const estimatedTokensPerOutput=Object.fromEntries([...tokenEstimatePanel.querySelectorAll('[data-image-token-key]')]
            .filter(input=>input.value!=='').map(input=>[input.dataset.imageTokenKey,Number(input.value)]));
          const data=await api(root.dataset.imageAssetComparisonUrl,{
            quantity,variations,sourcing_method:sourcingMethod,
            ...requestedConfiguration,output_currency:$('tf-currency').value,
            ...(Object.keys(estimatedTokensPerOutput).length?{estimated_tokens_per_output:estimatedTokensPerOutput}:{})
          });
          const entries=(data.options||[]).filter((entry)=>!isExcludedCatalogueTool(entry));
          if(!entries.length){
            target.innerHTML=`<p class="tf-note">${safe(data.warning||'No image-asset providers are currently mapped to this operation.')}</p>`;
            return;
          }
          const selectedKey=entry=>selected&&selected.entity_type===entry.entity_type&&
            String(selected.entity_id)===String(entry.entity_id)&&
            String(selected.pricing_record_id||'')===String(entry.pricing_record_id||'')&&
            String(selected.access_route_id||'')===String(entry.access_route_id||'');
          target.innerHTML=`<p class="tf-help">Server-calculated estimates cover ${safe(data.image_count)} requested outputs, including separate variations, in ${safe(data.output_currency)}. Shared scene references count once. Billing units are not directly comparable; formula usage or missing exchange rates remain incomplete rather than being treated as zero.</p><div class="tf-script-comparison-scroll"><table class="tf-script-comparison-table tf-image-comparison-table"><thead><tr><th>Select</th><th>Provider / offering</th><th>Model and suitability</th><th>Access route</th><th>Subscription plan</th><th>Billing and verified rate</th><th>Estimated visual-asset cost</th><th>Sources and assumptions</th></tr></thead><tbody>${entries.map((entry,index)=>{
            const evidence=(entry.evidence||[]).map(source=>source.source_url||source.description||'Price evidence').join('; ')||'No price evidence detail is available.';
            const plan=entry.subscription_plan||entry.pricing?.subscription_plan;
            const planText=plan
              ? `${plan.name} · ${plan.subscription_price} ${plan.currency} / ${plan.period}${plan.allowance_numeric===false?' · numeric allowance not documented':plan.included_quantity!=null?` · includes ${plan.included_quantity} ${plan.included_unit||'units'}`:''}`
              : 'Not applicable / not recorded';
            const formulaRates=(entry.pricing?.formula_spec?.components||[]).map(component=>
              `${component.rate} ${entry.currency||''} per ${component.billing_unit||'1'} ${component.unit} (${component.quantity_key})`).join('; ');
            const rate=entry.unit_rate!=null?`${safe(entry.unit_rate)} ${safe(entry.currency||'')} / ${safe(entry.unit||entry.pricing_method||'unit')}`:
              formulaRates?`Formula: ${safe(formulaRates)}`:'Unavailable';
            const total=entry.estimated_total!=null?`${safe(entry.estimated_total)} ${safe(entry.estimated_currency)}`:'Incomplete';
            const config=[entry.quality,entry.resolution,entry.aspect_ratio].filter(Boolean).join(' · ');
            const modelDescription=entry.service_description||'No suitability description is recorded in the catalogue.';
            const sourceDate=entry.evidence?.[0]?.checked_at||'verification date unavailable';
            return `<tr class="${selectedKey(entry)?'is-selected':''}"><td><button type="button" class="tf-button tf-button-small" data-select-asset-option="${index}" ${!entry.pricing_record_id?'disabled':''}>${selectedKey(entry)?'Selected':'Select'}</button></td><td><strong>${safe(entry.provider)}</strong><br>${safe(entry.offering_name||'Offering not recorded')}</td><td><strong>${safe(entry.service)}</strong><br><small>${safe(entry.entity_type==='model'?'Model':'Service')} · ${safe(modelDescription)}</small></td><td>${safe(entry.access_route||'No separate route')}<br><small>${safe([entry.route_type,entry.route_pricing_method].filter(Boolean).join(' · ')||'Provider service')}</small></td><td>${safe(planText)}</td><td>${rate}<br><small>${safe(entry.verification_status||'verification unavailable')} · checked ${safe(sourceDate)}</small></td><td><strong>${total}</strong>${entry.reason?`<br><small>${safe(entry.reason)}</small>`:''}</td><td><details><summary>Sources and assumptions</summary><p>${safe(evidence)}</p><p>${safe(quantity)} requested outputs + ${safe(variations)} variations · ${safe(config||'Provider-listed configuration')} · ${safe(data.output_currency)} total currency · as of ${safe(data.as_of)}.</p>${entry.source_url?`<p><a href="${safe(entry.source_url)}" target="_blank" rel="noopener noreferrer">Official pricing source</a></p>`:''}${entry.reason?`<p>${safe(entry.reason)}</p>`:''}</details></td></tr>`;
          }).join('')}</tbody></table></div>`;
          target.querySelectorAll('[data-select-asset-option]').forEach(button=>button.addEventListener('click',async()=>{
            const entry=entries[Number(button.dataset.selectAssetOption)];
            const price=entry.pricing||{};
            const selection={
              entity_type:entry.entity_type,entity_id:entry.entity_id,provider_id:entry.provider_id,
              offering_id:entry.offering_id||null,
              ...(entry.access_route_id?{access_route_id:entry.access_route_id}:{}),
              ...(entry.subscription_plan_id?{subscription_plan_id:entry.subscription_plan_id}:{}),
              pricing_record_id:entry.pricing_record_id,
              ...(entry.configuration&&Object.keys(entry.configuration).length?{configuration:entry.configuration}:{}),
              label:`${entry.provider} · ${entry.service}${entry.access_route?` · ${entry.access_route}`:''}`,
              assumptions:{
                quantity:String(quantity),billable_quantity:String(quantity+variations),
                billing_unit:entry.unit==='formula'?null:(entry.unit||'image'),
                quantity_source:'user_estimate',sourcing_method:sourcingMethod,
                total_variations:String(variations),requested_configuration:requestedConfiguration,
                ...(entry.formula_quantities?{
                  formula_quantities:entry.formula_quantities,
                  formula_quantities_source:entry.formula_quantities_source
                }:{})
              }
            };
            const previous=requirementState.catalogue_selections[key];
            requirementState.catalogue_selections[key]=selection;
            try{
              await api(root.dataset.requirementsUrl,{
                ...Object.fromEntries(['characters','scenes','voices','assets','audio'].map(name=>[name,requirementState[name]])),
                confirmed:requirementState.confirmed,catalogue_selections:requirementState.catalogue_selections
              });
              selected=selection;
              setStageMode('image_visual_assets','tool');
              box.querySelector('[data-current-selection]').textContent=`Selected: ${selection.label}`;
              target.hidden=true;invalidateEstimate();
            }catch(error){
              if(previous)requirementState.catalogue_selections[key]=previous;
              else delete requirementState.catalogue_selections[key];
              target.insertAdjacentHTML('afterbegin',`<p class="tf-alert">${safe(error.message)}</p>`);
            }
          }));
          return;
        }
        const data=await getJson(`${root.dataset.stageCatalogueUrl}?calculator_type=talking_flyer&stage_id=${encodeURIComponent(stage)}`);
        const activity=module==='voices'?(item.method==='voice-conversion'?['voice_replacement']:['voice_narration']):
          item.kind==='sound-effect'||item.kind==='sound_effect'?['sound_effects']:item.kind==='ambient-audio'?['music','sound_effects']:['music'];
        const toolRows=(data.tools||[]).filter(tool=>(tool.activities||[]).some(value=>activity.includes(value)));
        const entries=[];
        toolRows.forEach(tool=>{
          const prices=tool.pricing||[];
          if(!prices.length)entries.push({type:'tool',id:tool.id,provider:tool.provider,provider_id:tool.provider_id,offering:tool.offering_name,offering_id:tool.offering_id,name:tool.name,pricing_status:tool.pricing_status,activities:tool.activities,price:null});
          else prices.forEach(price=>entries.push({type:'tool',id:tool.id,provider:tool.provider,provider_id:tool.provider_id,offering:tool.offering_name,offering_id:tool.offering_id,name:tool.name,pricing_status:tool.pricing_status,activities:tool.activities,price}));
        });
        const voiceWorkflows=new Set(['audio-to-audio','text-to-speech','speech-generation','audio-generation']);
        if(module==='voices')(data.models||[]).forEach(model=>{
          if(!(model.workflows||[]).some(workflow=>voiceWorkflows.has(workflow.slug)))return;
          const prices=model.pricing||[], routes=model.routes||[];
          routes.forEach(route=>{
            const matching=prices.filter(price=>price.access_route?.id===route.id&&
              (voiceWorkflows.has(price.workflow)||!price.workflow)&&
              (module==='assets'||!price.configuration||Object.keys(price.configuration).length===0));
            if(!matching.length)entries.push({type:'model',id:model.id,provider:model.provider,provider_slug:model.provider_slug,model_slug:model.slug,version:model.version,model_provider_id:model.provider_id,
              provider_id:route.provider_id,offering:route.offering,offering_id:route.offering_id,route_id:route.id,route_name:route.name,
              route_type:route.route_type,route_method:route.pricing_method,subscription_plan:route.subscription_plan,
              name:`${model.name} ${model.version}`,pricing_status:model.pricing_status,verification_status:model.verification_status,price:null});
            else matching.forEach(price=>entries.push({type:'model',id:model.id,provider:model.provider,provider_slug:model.provider_slug,model_slug:model.slug,version:model.version,model_provider_id:model.provider_id,
              provider_id:route.provider_id,offering:route.offering,offering_id:route.offering_id,route_id:route.id,route_name:route.name,
              route_type:route.route_type,route_method:route.pricing_method,subscription_plan:route.subscription_plan,
              name:`${model.name} ${model.version}`,pricing_status:model.pricing_status,verification_status:price.verification_status,price}));
          });
          const generic=prices.filter(price=>!price.access_route&&
            (module==='assets'?(price.workflow==='image-generation'||!price.workflow):(voiceWorkflows.has(price.workflow)||!price.workflow))&&
            (module==='assets'||!price.configuration||Object.keys(price.configuration).length===0));
          generic.forEach(price=>entries.push({type:'model',id:model.id,provider:model.provider,provider_slug:model.provider_slug,model_slug:model.slug,version:model.version,model_provider_id:model.provider_id,
            provider_id:model.provider_id,name:`${model.name} ${model.version}`,pricing_status:model.pricing_status,
            verification_status:price.verification_status,price}));
        });
        const modelDetails=new Map();
        await Promise.all([...new Map(entries.filter(entry=>entry.type==='model').map(entry=>[entry.id,entry])).values()].map(async entry=>{
          const path=root.dataset.capabilitiesTemplate.replace('__provider__',encodeURIComponent(entry.provider_slug||''))
            .replace('__model__',encodeURIComponent(entry.model_slug||''));
          try{const detail=await getJson(`${path}?version=${encodeURIComponent(entry.version||'')}`);modelDetails.set(entry.id,detail);}
          catch(error){modelDetails.set(entry.id,{capabilities:[],capability_error:error.message});}
        }));
        entries.forEach(entry=>{if(entry.type==='model'){entry.capability_data=modelDetails.get(entry.id)||{};entry.capabilities=entry.capability_data.capabilities||[];}});
        if(!entries.length){target.innerHTML='<p class="tf-note">No active catalogue options are mapped to this operation.</p>';return;}
        target.innerHTML=`<p class="tf-help">Options are filtered for this requirement. Each row is selectable and uses the catalogue billing basis shown; different units are not ranked as equivalent.</p><div class="tf-comparison-scroll"><table class="tf-script-comparison-table"><thead><tr><th>Select</th><th>Provider</th><th>Service / model</th><th>Access route / plan</th><th>Billing and verified price</th><th>Estimated item cost</th><th>Evidence</th></tr></thead><tbody>${entries.map((entry,index)=>{
          const price=entry.price||{}, verified=entry.verification_status||price.verification_status||entry.pricing_status||'verification unavailable';
          const quote=entry.type==='tool'?formatCatalogueRate(price):
            price.rate!=null?`${safe(price.rate)} ${safe(price.currency||'')} per ${safe(price.unit||price.method||'unit')}`:price.formula_spec?`Structured formula · ${safe(price.currency||'')}`:'Pricing incomplete: no effective price applies to this route.';
          const plan=entry.subscription_plan||price.subscription_plan;
          const planText=plan?`${safe(plan.name)} · ${safe(plan.subscription_price)} ${safe(plan.currency)} / ${safe(plan.period)}${plan.included_quantity!=null?` · includes ${safe(plan.included_quantity)} ${safe(plan.included_unit||'units')}`:' · included allowance unknown'}`:'No plan / not applicable';
          const config=price.configuration&&Object.keys(price.configuration).length?JSON.stringify(price.configuration):'';
          const evidence=price.evidence||[];
          const capabilityLines=(entry.capabilities||[]).map(capability=>`${capability.label||capability.key}: ${capability.status}${capability.value?` (${capability.value}${capability.unit?` ${capability.unit}`:''})`:''}${capability.configuration?.selectable?' · verified/selectable':''}`).join('; ');
          const isSelected=selected&&selected.entity_type===entry.type&&String(selected.entity_id)===String(entry.id)&&
            String(selected.pricing_record_id||'')===String(price.id||'')&&String(selected.access_route_id||'')===String(entry.route_id||'');
          const itemEstimate=price.rate!=null&&Number(price.rate)===0?'0.00 USD (zero-rate record)':price?.rate!=null?`Calculated after selection · ${quote}`:price?.formula_spec?'Calculated after formula quantities are supplied':'Incomplete: no effective price';
          const evidenceText=evidence.map(source=>`${source.source_url||source.description||source.evidence_description||'source not recorded'} · ${source.verification_status||verified}`).join('; ')||'No price evidence detail is available.';
          return `<tr class="${isSelected?'is-selected':''}"><td><button type="button" class="tf-button tf-button-small" data-select-option="${index}" ${entry.type==='model'&&!entry.route_id&&!price.id?'disabled':''}>${isSelected?'Selected':'Select'}</button></td><td><strong>${safe(entry.provider)}</strong><br>${safe(entry.offering||'')}</td><td><strong>${safe(entry.name)}</strong><br>${safe(entry.type==='tool'?'Service/tool':'Model version')}</td><td>${safe(entry.route_name||'Website / direct service')}<br>${safe(planText)}${plan&&!plan.allowance_numeric?' · allowance unavailable; not unlimited':''}</td><td>${safe(quote)}<br><small>${safe(verified)} · ${safe(price.method||entry.route_method||'method unavailable')}</small></td><td><strong>${safe(itemEstimate)}</strong></td><td><details><summary>Evidence and capabilities</summary>${config?`<p>Configuration: ${safe(config)}</p>`:''}${entry.activities?.length?`<p>Catalogue activities: ${safe(entry.activities.join(', '))}</p>`:''}${capabilityLines?`<p>Model capabilities: ${safe(capabilityLines)}</p>`:entry.capability_data?.capability_error?`<p>Model capabilities unavailable: ${safe(entry.capability_data.capability_error)}</p>`:'<p>No model capability records are available.</p>'}<p>${safe(evidenceText)}</p></details></td></tr>`;
        }).join('')}</tbody></table></div>`;
        entries.forEach((entry,index)=>{
          const price=entry.price||{};
          const assumptions=selected?.assumptions||{};
          const needsQuantity=Boolean(price.method)&&((entry.type==='tool'&&price.method!=='monthly_subscription')||
            (entry.type==='model'&&price.method!=='formula'));
          const components=price.formula_spec?.components||[];
          if(!needsQuantity&&!components.length)return;
          const cell=target.querySelectorAll('tbody tr')[index]?.children[5];
          if(!cell)return;
          const controls=document.createElement('div');
          controls.className='tf-requirement-fields tf-item-quantity-controls';
          if(needsQuantity){
            const label=document.createElement('label');
            label.textContent=`Billable quantity (${price.unit||'billable units'})`;
            const input=document.createElement('input');
            input.type='number';input.min='0';input.step='any';input.dataset.itemQuantity=String(index);
            input.value=assumptions.quantity??'';label.append(input);controls.append(label);
          }
          components.forEach(component=>{
            const label=document.createElement('label');
            label.textContent=`${component.quantity_key.replaceAll('_',' ')}${component.optional?' (optional)':''}`;
            const input=document.createElement('input');
            input.type='number';input.min='0';input.step=component.unit==='token'?'1':'any';
            input.dataset.itemFormulaQuantity=String(index);input.dataset.quantityKey=component.quantity_key;
            input.dataset.optional=String(Boolean(component.optional));
            input.value=assumptions.formula_quantities?.[component.quantity_key]??'';
            label.append(input);controls.append(label);
          });
          cell.append(controls);
        });
        target.querySelectorAll('[data-select-option]').forEach(button=>button.addEventListener('click',async()=>{
          const entry=entries[Number(button.dataset.selectOption)];
          const row=button.closest('tr');
          const quantity=row.querySelector('[data-item-quantity]')?.value;
          const formulaQuantities=Object.fromEntries([...row.querySelectorAll('[data-item-formula-quantity]')]
            .filter(input=>input.value!==''||input.dataset.optional==='true')
            .map(input=>[input.dataset.quantityKey,input.value===''?0:Number(input.value)]));
          const assumptions={
            ...(quantity!==undefined&&quantity!==''?{
              quantity:String(quantity),billable_quantity:String(quantity),
              billing_unit:entry.price?.unit||'billable units',quantity_source:'user_estimate'
            }:{}),
            ...(row.querySelector('[data-item-formula-quantity]')?{
              formula_quantities:formulaQuantities,formula_quantities_source:'user_estimate'
            }:{})
          };
          const selection={entity_type:entry.type,entity_id:entry.id,provider_id:entry.provider_id,offering_id:entry.offering_id||null,
            ...(entry.route_id?{access_route_id:entry.route_id}:{}),...(entry.price?.id?{pricing_record_id:entry.price.id}:{}),
            ...(entry.subscription_plan?.id?{subscription_plan_id:entry.subscription_plan.id}:{}),
            ...(Object.keys(assumptions).length?{assumptions}:{}),
            label:`${entry.provider} · ${entry.name}${entry.route_name?` · ${entry.route_name}`:''}${entry.price?.method?` · ${entry.price.method}`:''}`};
          requirementState.catalogue_selections[key]=selection;
          try{await api(root.dataset.requirementsUrl,{...Object.fromEntries(['characters','scenes','voices','assets','audio'].map(name=>[name,requirementState[name]])),confirmed:requirementState.confirmed,catalogue_selections:requirementState.catalogue_selections});
            selected=selection;box.querySelector('[data-current-selection]').textContent=`Selected: ${selection.label}`;target.hidden=true;invalidateEstimate();
          }catch(error){delete requirementState.catalogue_selections[key];target.insertAdjacentHTML('afterbegin',`<p class="tf-alert">${safe(error.message)}</p>`);}
        }));
      }catch(error){target.innerHTML=`<p class="tf-alert">${safe(error.message)}</p>`;}
    });
  };
  const renderRequirements=()=>{
    Object.entries(requirementFields).forEach(([module,fields])=>{const list=document.querySelector(`[data-requirement-list="${module}"]`);if(!list)return;list.replaceChildren();requirementState[module].forEach((item,index)=>{const card=document.createElement('article');card.className='tf-requirement-card';card.innerHTML=`<header><strong>${safe(item.name||`New ${module.slice(0,-1)}`)}</strong><button type="button" class="tf-link-button" data-remove>Remove</button></header>`;const grid=document.createElement('div');grid.className='tf-requirement-fields';fields.forEach(([key,label,type])=>{const wrap=document.createElement('label');wrap.textContent=label;let input;if(type==='textarea'){input=document.createElement('textarea');input.rows=2;}else if(type==='checkbox'){input=document.createElement('input');input.type='checkbox';input.checked=Boolean(item[key]);}else if(type.startsWith('select:')){input=document.createElement('select');type.slice(7).split(',').forEach(value=>{const option=document.createElement('option');option.value=value;option.textContent=value.replaceAll('-',' ');input.append(option);});input.value=item[key]||input.options[0]?.value;}else{input=document.createElement('input');input.type=type;input.value=item[key]??'';}input.dataset.field=key;if(type==='checkbox')wrap.prepend(input);else wrap.append(input);grid.append(wrap);});card.append(grid);attachItemComparison(card,module,item);card.querySelector('[data-remove]').addEventListener('click',()=>{requirementState[module].splice(index,1);delete requirementState.catalogue_selections[`${module}:${item.id}`];renderRequirements();markRequirementsChanged();});grid.addEventListener('change',()=>{fields.forEach(([key,,type])=>{const el=grid.querySelector(`[data-field="${key}"]`);item[key]=type==='checkbox'?el.checked:el.value;});card.querySelector('strong').textContent=item.name||`New ${module.slice(0,-1)}`;markRequirementsChanged();});grid.addEventListener('input',()=>{fields.forEach(([key,,type])=>{if(type==='checkbox')return;const el=grid.querySelector(`[data-field="${key}"]`);item[key]=el.value;});card.querySelector('strong').textContent=item.name||`New ${module.slice(0,-1)}`;markRequirementsChanged();});list.append(card);});});const check=$('tf-requirements-confirmed');if(check)check.checked=requirementState.confirmed;renderSharedRequirements();
  };
  let requirementSaveTimer;
  const persistRequirements=()=>{if(!requirementState.ready)return;clearTimeout(requirementSaveTimer);requirementSaveTimer=setTimeout(async()=>{if(requirementState.saving){requirementState.dirty=true;return;}requirementState.saving=true;reqStatus('Saving production requirements…');try{const body={...Object.fromEntries(Object.entries(requirementState).filter(([key])=>['characters','scenes','voices','assets','audio'].includes(key))),catalogue_selections:requirementState.catalogue_selections,confirmed:requirementState.confirmed};const result=await api(root.dataset.requirementsUrl,body);Object.assign(requirementState,result.breakdown||{});requirementState.catalogue_selections=result.catalogue_selections||requirementState.catalogue_selections;renderSharedRequirements();reqStatus('Production requirements saved.');}catch(error){reqStatus(`Could not save requirements: ${error.message}`,'error');}finally{requirementState.saving=false;if(requirementState.dirty){requirementState.dirty=false;persistRequirements();}}},300);};
  async function flushRequirements(){
    if(!requirementState.ready)return;
    clearTimeout(requirementSaveTimer);
    while(requirementState.saving)await new Promise((resolve)=>setTimeout(resolve,40));
    requirementState.saving=true;
    try{
      const body={...Object.fromEntries(Object.entries(requirementState).filter(([key])=>['characters','scenes','voices','assets','audio'].includes(key))),catalogue_selections:requirementState.catalogue_selections,confirmed:requirementState.confirmed};
      const result=await api(root.dataset.requirementsUrl,body);
      Object.assign(requirementState,result.breakdown||{});requirementState.catalogue_selections=result.catalogue_selections||requirementState.catalogue_selections;
      renderSharedRequirements();reqStatus('Production requirements saved.');
    }finally{requirementState.saving=false;if(requirementState.dirty){requirementState.dirty=false;persistRequirements();}}
  }
  document.querySelectorAll('[data-requirement-add]').forEach(button=>button.addEventListener('click',()=>{const module=button.dataset.requirementAdd;requirementState[module].push({id:crypto.randomUUID(),...(module==='assets'?{shared:true}:{}),...(module==='characters'?{character_type:'human'}:{})});renderRequirements();markRequirementsChanged();}));
  $('tf-requirements-confirmed')?.addEventListener('change',event=>{requirementState.confirmed=event.target.checked;persistRequirements();});
  Promise.resolve().then(()=>getJson(root.dataset.requirementsUrl)).then(data=>{const saved=starting?.production_requirements||data.breakdown||{};Object.assign(requirementState,saved);requirementState.catalogue_selections=saved.catalogue_selections||data.catalogue_selections||{};requirementState.ready=true;renderRequirements();if(requirementState.assets.some(item=>!item.exists_already&&requirementState.catalogue_selections[`assets:${item.id}`]))setStageMode('image_visual_assets','tool');reqStatus('Saved requirements are ready to edit.');queueScriptComparison();}).catch(error=>{requirementState.ready=true;renderRequirements();reqStatus(`Requirements could not load: ${error.message}`,'error');queueScriptComparison();});
  const safe = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const setStageMode = (stageId, mode) => {
    workflow?.setMode(stageId,mode);
    const selector=document.querySelector(`[data-stage-mode-selector="${stageId}"]`);
    if(selector)selector.value=mode;
  };
  const formatCatalogueRate=price=>{
    if(price?.rate==null)return price?.formula_spec?'Formula pricing':'Price unavailable';
    const unit=price.unit||'unit';
    const rate=Number(price.rate)===0?'0':String(price.rate).replace(/(\.\d*?[1-9])0+$/,'$1').replace(/\.0+$/,'');
    const basis=price.method==='per_1000_units'?`per 1,000 ${unit}`:
      price.method==='monthly_subscription'?`per ${unit||'month'}`:
        price.method==='fixed_project'?'per project':`per ${unit}`;
    return `${rate} ${price.currency||''} ${basis}`.trim();
  };
  const formatExactAmount=(rounded,exact,currency)=>{
    const amount=exact??rounded;
    const roundingNote=Number(amount)!==Number(rounded)?` (rounded to ${rounded} ${currency})`:'';
    return `${amount} ${currency}${roundingNote}`;
  };
  const csrf = () => document.cookie.split('; ').find((x) => x.startsWith('csrftoken='))?.split('=').slice(1).join('=') || '';
  const message = (text = '', kind = '') => { const el = $('tf-message'); el.textContent = text; el.className = `tf-message ${kind}`; };
  const alertBox = (target, text = '') => { target.textContent = text; target.hidden = !text; };
  const api = async (url, body) => {
    const response = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: {'Content-Type':'application/json', 'X-CSRFToken':csrf()}, body: JSON.stringify(body) });
    const data = await response.json();
    if ((!response.ok && !(response.status === 422 && data.status === 'incomplete')) || data.success === false) throw new Error(data.error || `Request failed (${response.status}).`);
    return data;
  };
  const getJson = async (url) => { const response = await fetch(url, {credentials:'same-origin'}); const data = await response.json(); if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`); return data; };
  const step = (index) => {
    if (index < 0 || index > 6) return;
    if (index > 0 && state.step === 0 && !requirementState.ready) { message('Loading the production breakdown. Please wait a moment.', 'warning'); return; }
    if (index > 0 && !state.narration) { message('Enter a script and calculate narration timing before continuing.', 'error'); return; }
    if (index > 4 && !hasValidClipPlan()) { message('Plan 1–100 clips in Video Generation & Animation before continuing.', 'error'); return; }
    state.step = index;
    document.querySelectorAll('.tf-step').forEach((el) => { const active = Number(el.dataset.step) === index; el.hidden = !active; el.classList.toggle('is-active', active); });
    const stageIds=['script_creative_development','image_visual_assets','voice_audio_production','video_generation_animation','editing_finishing','project_cost_assumptions'];
    document.querySelectorAll('[data-progress]').forEach((el) => {
      const n=Number(el.dataset.progress), stage=workflow?.getStages().find((row)=>row.stage_id===stageIds[n]);
      el.classList.toggle('is-current',n===index);el.classList.toggle('is-done',n<index&&stage?.selection_mode!=='skip');el.classList.toggle('is-skipped',stage?.selection_mode==='skip');el.classList.toggle('is-incomplete',n<index&&stage?.selection_mode!=='skip'&&!(n===0?state.narration:n===3?hasValidClipPlan():true));
    });
    $('tf-previous').disabled = index === 0;
    $('tf-next').hidden = index === 6;
    $('tf-skip-stage').hidden = index === 0 || index === 6;
    $('tf-skip-stage').textContent = index === 5 ? 'Skip cost assumptions' : 'Skip this stage';
    if(index===6)renderReviewSummary();
    message('');
    window.scrollTo({top: root.offsetTop - 16, behavior:'smooth'});
  };
  function renderReviewSummary(){
    const stages=workflow?.getStages()||[];
    const stageNames={script_creative_development:'Script & Creative Development',image_visual_assets:'Image & Visual Assets',voice_audio_production:'Voice & Audio Production',video_generation_animation:'Video Generation & Animation',editing_finishing:'Editing & Finishing',project_cost_assumptions:'Project Cost Assumptions'};
    const selected=toolsData.filter((tool)=>document.querySelector(`[data-tool="${tool.id}"]`)?.checked).map((tool)=>`${tool.provider} · ${tool.name}`);
    const components=selectedGroups().map((group)=>`${group.name} · ${group.model.name} v${group.model.version}`);
    const clips=state.plan?.clips||[];
    const financial=state.result?.commercial;
    $('tf-review-summary').innerHTML=`<section><h3>Scriptwriting and Creative Development</h3><p>Script: ${safe($('tf-script').value)}</p><p>${safe(state.narration?.word_count??0)} words · ${safe(state.narration?.wpm??wpm())} WPM · ${safe(state.narration?.duration_display||'Narration timing not calculated')} · preferred maximum ${safe(selectedDurations()[0]||'—')} seconds · ${safe(clips.length)} ${state.planIsDraft?'draft clips for estimates':'planned clips'} · ${safe($('tf-reserved').value||'0')} reserved seconds per clip.${state.planIsDraft?' Review or change the clips in Video Generation & Animation.':''}</p>${clips.map((clip)=>`<details><summary>Clip ${safe(clip.sequence_number)} · ${safe(clip.generated_duration_seconds)} seconds generated</summary><p>${safe(clip.narration_text)}</p><p>${safe(clip.word_count)} words · ${safe(clip.reserved_duration_seconds)} seconds reserved · ${safe(clip.usable_narration_duration_seconds)} seconds usable narration.</p></details>`).join('')}</section><section><h3>Production choices</h3><p>Models: ${safe(components.join(', ')||'No separate video model selected')}.</p><p>Tools: ${safe(selected.join(', ')||'No tools selected')}.</p><p>Audio approach: ${safe($('tf-audio-approach').value)}.</p><ul>${stages.map((stage)=>`<li>${safe(stageNames[stage.stage_id])}: ${safe(stage.selection_mode)}${stage.labour?.amount&&Number(stage.labour.amount)>0?` · labour ${safe(stage.labour.amount)} ${safe($('tf-currency').value)}`:''}</li>`).join('')}</ul></section><section><h3>Financial summary</h3>${financial?`<p>Economic production cost: ${safe(financial.total_economic_production_cost??financial.total_estimated_production_cost??'Incomplete')} ${safe($('tf-currency').value)} · cash expenditure: ${safe(financial.cash_expenditure??financial.additional_cash_expenditure??'Not available')} · allocated subscriptions: ${safe(financial.allocated_subscription_cost??'Not available')} · contingency: ${safe(financial.contingency_cost??'Not available')} · selling price: ${safe(financial.suggested_selling_price??'Not set')} · profit/loss: ${safe(financial.gross_profit??'Not available')} · margin: ${safe(financial.gross_margin_percentage??'Not available')}%.</p>`:'<p>Calculate the estimate below to see costs, selling price and profit or loss.</p>'}</section>`;
  }
  let estimateTimer = null, draftPlanTimer = null, estimateRevision = 0, lastEstimatedRevision = -1;
  const invalidateEstimate = () => {
    estimateRevision += 1;
    state.result = null; $('tf-save-estimate').disabled = true; $('tf-cost-result').hidden = true;
    if (estimateTimer) clearTimeout(estimateTimer);
    if (draftPlanTimer) clearTimeout(draftPlanTimer);
    document.querySelectorAll('[data-operation-estimate]').forEach((panel)=>{panel.textContent='Selections changed; updating this stage estimate…';});
    if (!hasValidClipPlan()) {
      const script=$('tf-script').value.trim(), duration=selectedDurations()[0];
      if (state.narration && script && duration) {
        const revision=estimateRevision;
        document.querySelectorAll('[data-operation-estimate]').forEach((panel)=>{panel.textContent='Preparing a draft clip plan so the server can estimate this operation…';});
        draftPlanTimer=setTimeout(()=>prepareDraftEstimatePlan(revision),300);
      } else {
        const status=!script?'Add a script to calculate narration and operation costs.':!duration?'Choose a preferred clip duration to estimate operation costs.':'Calculating narration timing before estimating operation costs…';
        document.querySelectorAll('[data-operation-estimate]').forEach((panel)=>{panel.textContent=status;});
      }
      return;
    }
    estimateTimer = setTimeout(refreshOperationEstimates, 650);
  };
  async function prepareDraftEstimatePlan(revision) {
    if(revision!==estimateRevision||hasValidClipPlan())return;
    const script=$('tf-script').value.trim(), durations=selectedDurations();
    if(!script||!state.narration||!durations.length)return;
    try {
      const reserved=$('tf-reserved').value||'0';
      const data=await api(root.dataset.clipUrl,{narration:script,wpm:wpm(),clip_options:durations.map((duration_seconds)=>({duration_seconds,reserved_seconds:reserved})),segmentation:{sentence_boundary_preference:true,sentence_boundary_tolerance:0.2}});
      if(revision!==estimateRevision)return;
      if(!Array.isArray(data.clips))throw new Error('The clip planner returned no clip list. Recalculate narration timing and try again.');
      if(!data.validation?.is_valid)throw new Error('The draft failed clip-plan validation. Check the script and clip-duration settings, then re-plan.');
      if(data.clips.length<1)throw new Error('The script produced no spoken words after server normalization. Add spoken words and try again.');
      if(data.clips.length>100)throw new Error(`This script needs ${data.clips.length} clips, above the 100-clip costing limit. Shorten it or choose longer clips, then re-plan.`);
      state.plan=data;state.planIsDraft=true;renderPlan(data,{draft:true});renderClipAssignments();
      await refreshOperationEstimates();
    } catch(error) {
      if(revision!==estimateRevision)return;
      document.querySelectorAll('[data-operation-estimate]').forEach((panel)=>{panel.textContent=`Estimate unavailable: ${error.message}. Review the script and clip duration, then try again.`;});
    }
  }
  async function refreshOperationEstimates() {
    if(!hasValidClipPlan()){
      document.querySelectorAll('[data-operation-estimate]').forEach((panel)=>{panel.textContent='A valid clip plan is required to calculate this connected production operation. Create or re-plan 1–100 clips from the current script, then try again.';});
      return false;
    }
    const revision = estimateRevision;
    const panels = [...document.querySelectorAll('[data-operation-estimate]')];
    panels.forEach((panel) => { panel.textContent = 'Updating estimate from the catalogue pricing service…'; });
    try {
      await flushRequirements();
      const scriptMode = document.querySelector('[data-stage-mode-selector="script_creative_development"]')?.value || 'manual';
      const scriptGroup = state.groups.get('scriptwriting-creative-development');
      const scriptToolChecked = Boolean(document.querySelector('[data-tool-stage="script_creative_development"] input[data-tool]:checked'));
      if (scriptMode === 'tool' && !scriptGroup?.model && !scriptToolChecked) {
        const scriptPanel = panels.find((panel) => panel.dataset.operationEstimate === 'script_creative_development');
        const selectedUnpricedScriptTool = toolsData.find((tool) => !isExcludedCatalogueTool(tool) && tool.activities?.includes('script') && tool.production_stages?.includes('script_creative_development') && document.querySelector(`[data-tool-stage="script_creative_development"] [data-tool="${tool.id}"]`)?.checked && !(tool.pricing || []).length);
        if (scriptPanel) {
          scriptPanel.innerHTML = `<strong>Choose a priced writing model to estimate this script</strong><p>${selectedUnpricedScriptTool ? `${safe(selectedUnpricedScriptTool.provider)} · ${safe(selectedUnpricedScriptTool.name)} has no effective catalogue price and cannot be estimated.` : 'No writing model has been selected yet.'} Select a provider, offering, access route, model and priced option under Scriptwriting and creative development above, or switch Script stage choice to Write or refine manually or No script work needed.</p>`;
        }
        return false;
      }
      const payload = buildPayload({ allowEmptyPreview: true });
      const data = await api(root.dataset.estimateUrl, payload);
      if (revision !== estimateRevision) return false;
      const rows = new Map((data.production_stages || []).map((row) => [row.stage_id, row]));
      panels.forEach((panel) => {
        const row = rows.get(panel.dataset.operationEstimate);
        if (!row) { panel.textContent = 'No production cost is linked to this operation yet.'; return; }
        const selectedStageTools=(data.production_tool_costs||[]).filter((item)=>item.stage_id===panel.dataset.operationEstimate);
        const stageProviderLabels=[...new Set(selectedStageTools.map((item)=>item.provider).filter(Boolean))];
        const stageProviderLabel=stageProviderLabels.length
          ?`Stage provider${stageProviderLabels.length===1?'':'s'} selected: ${stageProviderLabels.join(', ')} (not assigned to individual assets)`
          :null;
        const selectedItems=(data.production_item_costs||[]).filter((item)=>item.stage_id===panel.dataset.operationEstimate&&(item.catalogue_selection||item.item_type==='asset'));
        const unpricedItems=selectedItems.filter((item)=>item.cost_status==='incomplete');
        const amount = row.total_stage_cost == null ? `Incomplete${row.known_stage_cost!=null?` · known stage costs ${formatExactAmount(row.known_stage_cost,row.known_stage_cost_exact,row.currency)}`:' · known stage lines shown below'}${unpricedItems.length?` · ${unpricedItems.length} requirement item amount${unpricedItems.length===1?'':'s'} incomplete`:''}` : formatExactAmount(row.total_stage_cost,row.total_stage_cost_exact,row.currency);
        const components = (row.cost_components || []).map((item) => {
          const pricing=item.pricing_assumptions||{}, basis=[item.pricing_method||pricing.method, item.billable_quantity!=null?`${item.billable_quantity} ${pricing.unit||'billable units'}`:item.estimated_usage!=null?`usage ${item.estimated_usage} ${pricing.unit||''}`:null].filter(Boolean).join(' · ');
          const verification=pricing.verification_status;
          const zero=Number(item.total_cost)===0;
          const status=zero?(verification==='officially_documented'||verification==='independently_tested'?'verified zero':'zero rate · verification unavailable'):(item.status||'priced');
          return `${item.name || item.source_type}: ${item.total_cost == null ? 'unpriced' : `${item.total_cost} ${item.currency}`} (${status}${basis?` · ${basis}`:''})`;
        });
        const itemLines=selectedItems.map((item)=>{
          const price=item.pricing||{},catalogue=item.resolved_catalogue||{},quantity=item.assumptions?.quantity,rate=price.rate;
          const rateBasis=rate==null?(price.formula_spec?'formula price; quantity components required':'no effective price recorded'):formatCatalogueRate(price);
          const zeroSubscription=item.cost_status==='priced_zero'&&price.method==='monthly_subscription';
          const amountText=zeroSubscription
            ?`0.00 ${item.estimated_currency} · ${price.subscription_plan?.name||'Free'} monthly subscription; no per-asset usage charge`
            :item.cost_status==='priced_zero'?`0.00 ${item.estimated_currency} · explicit zero or existing-asset record`
              :item.cost_status==='priced'?`${formatExactAmount(item.estimated_cost,item.estimated_cost_exact,item.estimated_currency)} · verified calculated item cost`
                :item.cost_status==='included_in_stage_total'?`included in matching stage tool total ${item.covered_stage_cost} ${item.estimated_currency} · not added again`
                  :`amount incomplete${quantity?` for quantity ${quantity} ${item.assumptions?.billing_unit||''}`:''}; rate ${rateBasis}; not included in the stage total`;
          const links=[item.relationships?.shared?'shared asset (one item)':null,item.relationships?.variation_of?`variation of ${item.relationships.variation_of}`:null].filter(Boolean).join(' · ');
          return `${item.item_type}: ${item.item_name} · ${catalogue.provider_name||stageProviderLabel||'provider unavailable'} / ${catalogue.name||(stageProviderLabel?'asset provider not assigned':'selection unavailable')} · ${amountText}${links?` · ${links}`:''}${item.cost_incomplete_reason||item.incomplete_reason?` · ${item.cost_incomplete_reason||item.incomplete_reason}`:''}`;
        });
        const operationPriceRows=[
          ...selectedItems.map((item)=>{
            const price=item.pricing||{},catalogue=item.resolved_catalogue||{};
            const rate=formatCatalogueRate(price);
            const rawQuantity=item.assumptions?.billable_quantity??item.assumptions?.quantity;
            const quantity=rawQuantity==null?'Not supplied':`${rawQuantity}${item.assumptions?.billing_unit?` ${item.assumptions.billing_unit}`:''}`;
            const amount=item.cost_status==='priced'||item.cost_status==='priced_zero'
              ?formatExactAmount(item.estimated_cost,item.estimated_cost_exact,item.estimated_currency)
              :item.cost_status==='included_in_stage_total'
                ?`Included in stage total (${item.covered_stage_cost} ${item.estimated_currency})`
                :'Incomplete';
            return {provider:catalogue.provider_name||stageProviderLabel||'Provider unavailable',service:`${item.item_name} · ${catalogue.name||(stageProviderLabel?'asset provider not assigned':'service unavailable')}`,rate,quantity,amount};
          }),
          ...(data.production_tool_costs||[]).filter((item)=>item.stage_id===panel.dataset.operationEstimate).map((item)=>{
            const usage=item.usage_pricing_snapshot||{},subscription=item.subscription_pricing_snapshot||{};
            const rate=usage.rate!=null?formatCatalogueRate(usage)
              :subscription.rate!=null?formatCatalogueRate(subscription)
                :'Price unavailable';
            const rawQuantity=item.billable_usage_quantity??item.usage_quantity;
            const quantity=rawQuantity==null?'Not supplied':`${rawQuantity}${usage.unit?` ${usage.unit}`:''}`;
            return {provider:item.provider||'Provider unavailable',service:item.name||'Production tool',
              rate,quantity,
              amount:item.known_cost==null?'Incomplete':`${item.known_cost} ${row.currency}`};
          })
        ];
        const operationPriceTable=operationPriceRows.length
          ?`<div class="tf-operation-table-scroll"><table class="tf-operation-price-table"><thead><tr><th>Provider</th><th>Asset / service</th><th>Catalogue price</th><th>Billable quantity</th><th>Estimated item cost</th></tr></thead><tbody>${operationPriceRows.map((item)=>`<tr><td>${safe(item.provider)}</td><td>${safe(item.service)}</td><td>${safe(item.rate)}</td><td>${safe(item.quantity)}</td><td>${safe(item.amount)}</td></tr>`).join('')}</tbody></table></div>`:'';
        const sceneCosts=panel.dataset.operationEstimate==='image_visual_assets'?(data.production_scene_costs||[]):[];
        const sceneTable=sceneCosts.length?`<h4>Visual asset scene subtotals</h4><p>Shared assets appear in each relevant scene subtotal; the operation total counts each asset once.</p><div class="tf-operation-table-scroll"><table class="tf-operation-price-table"><thead><tr><th>Scene</th><th>Visual assets</th><th>Scene subtotal</th></tr></thead><tbody>${sceneCosts.map((scene)=>{
          const linkedAssets=scene.item_costs||[];
          const assetText=linkedAssets.length?linkedAssets.map(item=>`${item.item_name}${item.shared?' (shared)':''}: ${item.estimated_cost!=null?formatExactAmount(item.estimated_cost,item.estimated_cost_exact,scene.currency):'Incomplete'}`).join('; '):'No visual assets linked';
          const subtotal=linkedAssets.length
            ?scene.total_cost!=null?formatExactAmount(scene.total_cost,scene.total_cost_exact,scene.currency):`Incomplete · known ${formatExactAmount(scene.known_partial_cost,scene.known_partial_cost_exact,scene.currency)}`
            :'—';
          return `<tr><td>${safe(scene.scene_name)}</td><td>${safe(assetText)}</td><td>${safe(subtotal)}</td></tr>`;
        }).join('')}</tbody></table></div>`:'';
        const unassignedAssets=panel.dataset.operationEstimate==='image_visual_assets'?selectedItems.filter(item=>item.item_type==='asset'&&!(item.relationships?.scene_details||[]).length):[];
        const unassignedAssetNote=unassignedAssets.length?`<p>Not included in scene subtotals because no scene is associated: ${safe(unassignedAssets.map(item=>item.item_name).join(', '))}. Add the relevant scene(s) in each asset’s Associated scenes field.</p>`:'';
        const itemMissingReasons=unpricedItems.map((item)=>item.cost_incomplete_reason||item.incomplete_reason||`${item.item_name} has no calculated amount.`);
        const missing=(row.missing_information||[]).filter(info=>!itemMissingReasons.some(reason=>info.includes(reason))).join(' ');
        const lines=[...components,...itemLines];
        const scriptCosts = (scriptMode === 'tool' && scriptGroup?.model) ? (data.script_cost_estimates || null) : null;
        const scriptCostLines=(entries)=>`<ul>${(entries||[]).map((line)=>{
          const price=line.pricing_snapshot||{}, quantities=line.billing_quantities||{}, quantityText=Object.entries(quantities).map(([key,value])=>`${key.replaceAll('_',' ')} ${value}`).join(', ');
          const amount=line.known_cost==null?'Incomplete — price or required usage is unavailable':`${line.known_cost} ${line.currency||scriptCosts.historical_creation.currency}`;
          return `<li>${safe(line.cost_label||line.script_cost_section||line.model?.name||'Writing service')}: ${safe(line.model?.provider||'Provider unavailable')} ${safe(line.model?.name||'service unavailable')}${line.model?.version?` (${safe(line.model.version)})`:''} · ${safe(line.pricing_method||price.method||'catalogue price unavailable')}${line.offering?.name?` · ${safe(line.offering.name)}`:''}${line.access_route?.name?` · ${safe(line.access_route.name)}`:''}${line.subscription_plan_snapshot?.name?` · ${safe(line.subscription_plan_snapshot.name)}`:''} · ${safe(amount)}${quantityText?` · ${safe(quantityText)} (${safe(line.usage_basis||'catalogue quantities')})`:''}</li>`;
        }).join('')}</ul>`;
        const historical=scriptCosts?.historical_creation, future=scriptCosts?.additional_refinement;
        const scriptDetails=panel.dataset.operationEstimate==='script_creative_development'&&scriptCosts?`<section class="tf-script-cost-summary"><h4>Estimated historical script creation cost: ${safe(historical.total_cost??`Incomplete${historical.known_cost!=null?` · known ${historical.known_cost}`:''}`)} ${safe(historical.currency)}</h4><p>${safe(historical.basis)}</p><h5>Initial generation: ${safe(historical.initial_generation?.total_cost??(historical.initial_generation?.known_cost!=null?`known ${historical.initial_generation.known_cost}`:'Incomplete'))} ${safe(historical.currency)}</h5>${scriptCostLines(historical.initial_generation?.lines)}<h5>Revisions: ${safe(historical.revision_cost?.total_cost??(historical.revision_cost?.status==='not_selected'?'0.00':historical.revision_cost?.known_cost!=null?`known ${historical.revision_cost.known_cost}`:'Incomplete'))} ${safe(historical.currency)}</h5>${scriptCostLines(historical.revision_cost?.lines)}<h4>Estimated additional writing and refinement: ${safe(future.total_cost??(future.known_cost!=null?`Incomplete · known ${future.known_cost}`:'Incomplete'))} ${safe(future.currency)}</h4><p>${safe(future.basis)}${future.rounds?` · ${safe(future.rounds)} planned rounds`:''}</p>${scriptCostLines(future.lines)}${(historical.missing_information||[]).length?`<p>Historical pricing incomplete: ${safe(historical.missing_information.join(' '))}</p>`:''}${(future.missing_information||[]).length?`<p>Refinement pricing incomplete: ${safe(future.missing_information.join(' '))}</p>`:''}<p>Historical amounts are reconstructed estimates, not observed transactions. Future refinement is excluded from the current project total.</p></section>`:'';
        const isImageStage=panel.dataset.operationEstimate==='image_visual_assets';
        const operationName=isImageStage?'Image & Visual Assets Development':row.stage_name;
        const imageBillingNote=isImageStage?'<p>Simple total: add the selected asset and service costs shown above. A shared asset is counted once; a separate variation is another output. Rates may be per image, per licensed asset, token-based, or subscription access. A free subscription has no per-asset charge; its price remains $0 unless you select a verified paid plan or add a manual project expense. Unknown usage allowances are not treated as unlimited.</p>':'';
        panel.innerHTML = `<strong>${safe(operationName)} total operation price: ${safe(amount)}</strong><p>${safe(row.status)} · ${lines.length ? lines.map(safe).join(' · ') : row.selection_mode==='manual'?'Manual work; no AI generation charge is included.':row.selection_mode==='skip'?'Skipped; no operation charge is included.':'No catalogue item selected.'}</p>${operationPriceTable}${sceneTable}${unassignedAssetNote}${imageBillingNote}${missing ? `<p>${safe(missing)}</p>` : ''}${scriptDetails}`;
        if(panel.dataset.operationEstimate==='editing_finishing'){
          const editingTable=document.querySelector('#tf-tools-editing .tf-editing-comparison-table');
          if(editingTable){
            for(const toolLine of (data.production_tool_costs||[]).filter((item)=>item.stage_id==='editing_finishing')){
              editingTable.querySelectorAll(`[data-editing-estimate-tool="${toolLine.tool_id||toolLine.id||''}"]`).forEach((cell)=>{
                cell.textContent=toolLine.known_cost==null?'Incomplete':`${toolLine.known_cost} ${row.currency}`;
              });
            }
          }
        }
      });
      lastEstimatedRevision=revision;
      return true;
    } catch (error) {
      if (revision !== estimateRevision) return false;
      panels.forEach((panel) => { panel.textContent = `Estimate unavailable: ${error.message}. Complete the required selections and quantities to calculate.`; });
      return false;
    }
  }
  document.querySelectorAll('[data-stage-mode-selector]').forEach((select)=>{
    const id=select.dataset.stageModeSelector;
    select.addEventListener('change',()=>{setStageMode(id,select.value);invalidateEstimate();});
    setStageMode(id,select.value);
  });
  document.querySelector('[data-production-workflow]')?.addEventListener('input', invalidateEstimate);
  document.querySelector('[data-production-workflow]')?.addEventListener('change', (event)=>{
    const card=event.target.closest('[data-stage-id]');
    const mode=card?.querySelector('[data-mode]')?.value;
    if(card&&mode){const selector=document.querySelector(`[data-stage-mode-selector="${card.dataset.stageId}"]`);if(selector)selector.value=mode;}
    invalidateEstimate();
  });
  const sellingMethod = $('tf-selling-price-method'), sellingValue = $('tf-selling-price-value');
  sellingMethod.addEventListener('change',()=>{sellingValue.disabled=sellingMethod.value==='none';sellingValue.placeholder=sellingMethod.value==='markup'?'Markup percentage':sellingMethod.value==='target_margin'?'Target gross margin percentage':sellingMethod.value==='fixed_price'?'Selling price':'Not used';invalidateEstimate();});
  $('tf-contingency-method').addEventListener('change',(e)=>{const input=$('tf-contingency-value');input.disabled=e.target.value==='none';input.max=e.target.value==='percentage'?'100':'';invalidateEstimate();});
  $('tf-selling-price-value').addEventListener('input',invalidateEstimate); $('tf-contingency-value').addEventListener('input',invalidateEstimate);
  const wpm = () => $('tf-wpm').value === 'custom' ? $('tf-custom-wpm').value : $('tf-wpm').value;
  const selectedDurations = () => { const preset = $('tf-max-clip-duration').value; const value = preset === 'custom' ? $('tf-custom-duration').value : preset; return value ? [Number(value)] : []; };
  const invalidatePlan = (resetNarration=false) => { state.plan = null; state.planIsDraft=false; if(resetNarration)state.narration = null; $('tf-plan-clips').disabled = !state.narration; $('tf-plan-summary').hidden = true; $('tf-clips').replaceChildren(); invalidateEstimate(); };
  const countWords = (text) => text.trim() ? text.trim().split(/\s+/).length : 0;
  let scriptComparisonTimer, scriptComparisonRevision=0, scriptComparisonData=null, selectedScriptOptionId=null;
  function queueScriptComparison() {
    const revision=++scriptComparisonRevision;
    clearTimeout(scriptComparisonTimer);
    scriptComparisonTimer=setTimeout(async()=>{
      const target=$('tf-script-comparison');
      if(!target)return;
      target.textContent='Calculating estimates from the current script and provider catalogue…';
      const requirements=Object.fromEntries(['characters','scenes','voices','assets','audio']
        .map((key)=>[key,requirementState[key]]));
      try{
        const data=await api(root.dataset.scriptwritingComparisonUrl,{
          script:$('tf-script').value,
          requested_changes:$('tf-future-refinement-description').value,
          production_requirements:requirements,
          revision_rounds:Number($('tf-revision-rounds').value||0)
        });
        if(revision!==scriptComparisonRevision)return;
        scriptComparisonData=data;
        renderScriptComparison(data);
      }catch(error){
        if(revision!==scriptComparisonRevision)return;
        target.innerHTML=`<p class="tf-alert">Provider estimates are unavailable: ${safe(error.message)}</p>`;
      }
    },250);
  }
  function renderScriptComparison(data) {
    const target=$('tf-script-comparison');
    const rows=(data.options||[]).filter((option)=>!isExcludedCatalogueTool(option));
    const priceText=(price)=>{
      if(!price)return 'No effective price is recorded for this route.';
      if(price.method==='formula')return (price.formula_spec?.components||[])
        .map((component)=>`${component.quantity_key}: ${component.rate} ${price.currency} per ${component.billing_unit||'1'} ${component.unit||'unit'}`)
        .join('; ')||`Formula price · ${price.currency}`;
      return `${price.rate??'Unavailable'} ${price.currency||''} per ${price.unit||price.method}`;
    };
    const estimateText=(estimate)=>{
      if(estimate?.status!=='calculated')return `Incomplete estimate: ${estimate?.reason||'verified usage rates are unavailable.'}`;
      return `Initial ${estimate.initial_cost} ${estimate.currency} · revisions ${estimate.revision_cost} ${estimate.currency} · total ${estimate.total_cost} ${estimate.currency}`;
    };
    const planMarkup=(plan)=>plan
      ? `<p><strong>Subscription access:</strong> ${safe(plan.price)} ${safe(plan.currency)} / ${safe(plan.period)}. This is the plan purchase price, not a per-script charge; any existing-plan allocation or marginal usage is not established by this record.</p>`
      : '<p>No subscription plan is attached to this route.</p>';
    const optionRows=rows.map((option,index)=>{
      const estimate=option.estimate||{}, price=option.pricing;
      const capabilities=(option.capabilities||[]).map((capability)=>
        `${capability.name}: ${capability.status}${capability.value?` (${capability.value}${capability.unit?` ${capability.unit}`:''})`:''}`
      ).join('; ');
      const checked=selectedScriptOptionId===option.id;
      const source=price?.source_url||option.capabilities_url;
      const checkedAt=price?.checked_at||'verification date unavailable';
      return `<tr class="${checked?'is-selected':''}">
        <td><label class="tf-script-option-select"><input type="radio" name="tf-scriptwriting-option" value="${index}" ${checked?'checked':''}><span class="tf-sr-only">Select ${safe(option.provider)} ${safe(option.model)}</span></label></td>
        <td><strong>${safe(option.provider)}</strong><br>${safe(option.offering||'Offering unavailable')}</td>
        <td><strong>${safe(option.model)} ${safe(option.version||'')}</strong><br>${safe(option.model_description||'Model capabilities are not documented in this catalogue.')}</td>
        <td>${safe(option.access_route)}<br>${safe(option.route_type||'route type unavailable')} · ${safe(price?.method||option.access_method||'billing method unavailable')}</td>
        <td>${option.plan?`${safe(option.plan.name)} · ${safe(option.plan.price)} ${safe(option.plan.currency)} / ${safe(option.plan.period)}`:'Not applicable / not recorded'}${option.plan?'<br><small>Access price only; not a per-script cost.</small>':''}</td>
        <td>${safe(priceText(price))}<br><small>${safe(option.pricing_status||'pricing status unavailable')}${price?.checked_at?` · verified ${safe(checkedAt)}`:''}</small></td>
        <td><strong>${safe(estimateText(estimate))}</strong>${estimate?.assumptions?`<br><small>${safe(`${estimate.assumptions.input_tokens} estimated input tokens; ${estimate.assumptions.output_tokens} estimated output tokens; ${estimate.assumptions.revision_rounds} revision rounds.`)}</small>`:''}</td>
        <td><details><summary>Package evidence</summary>${planMarkup(option.plan)}<p>${safe(capabilities||'No model capability records are available.')}</p><p>Price source: ${source?`<a href="${safe(source)}" target="_blank" rel="noopener noreferrer">${safe(source)}</a>`:'not recorded'} · Last verified: ${safe(checkedAt)}.</p>${price?.evidence_description?`<p>${safe(price.evidence_description)}</p>`:''}${estimate?.reason?`<p>${safe(estimate.reason)}</p>`:''}</details></td>
      </tr>`;
    }).join('');
    target.innerHTML=`<p class="tf-help">Every row is estimated independently from effective server-side catalogue rates. Subscription prices are access costs, not per-script usage charges. A missing or unverified rate is shown as incomplete, never as zero.</p>
      ${rows.length?`<details class="tf-script-plan-catalogue"><summary>Compare provider models and access routes</summary><div class="tf-script-comparison-scroll"><table class="tf-script-comparison-table"><thead><tr><th>Select</th><th>Provider / offering</th><th>Model and suitability</th><th>Access route</th><th>Subscription plan</th><th>Billing and verified rate</th><th>Estimated script cost</th><th>Sources and assumptions</th></tr></thead><tbody>${optionRows}</tbody></table></div></details>`:'<p class="tf-note">No active model/route combinations are available for scriptwriting.</p>'}`;
    target.querySelectorAll('input[name="tf-scriptwriting-option"]').forEach((input)=>input.addEventListener('change',async()=>{
      const option=rows[Number(input.value)];
      const group=state.groups.get('scriptwriting-creative-development');
      if(!option||!group)return;
      const buttonText=`${option.provider} · ${option.model} · ${option.access_route}`;
      try{
        input.disabled=true;
        await group.restoreSelection({
          provider_id:option.provider_id, offering_id:option.offering_id,
          access_route_id:option.access_route_id, subscription_plan_id:option.plan?.id,
          video_model_id:option.model_id, pricing_record_id:option.pricing_record_id
        });
        selectedScriptOptionId=option.id;
        renderScriptComparison(scriptComparisonData);
        status(group,`Selected from comparison table: ${buttonText}.`);
        invalidateEstimate();
      }catch(error){
        input.disabled=false;
        target.insertAdjacentHTML('afterbegin',`<p class="tf-alert">Could not select this provider option: ${safe(error.message)}</p>`);
      }
    }));
  }
  const renderTiming = (data) => { $('tf-timing').innerHTML = `<strong>${data.word_count} words</strong><span>${data.duration_display} estimated narration</span><span>${data.wpm} words per minute</span><p>This timing is calculated by the narration service from your script and selected speaking speed.</p>`; $('tf-timing').hidden = false; };

  let timingTimer;
  const queueNarrationTiming=()=>{clearTimeout(timingTimer);if($('tf-script').value.trim())timingTimer=setTimeout(()=>$('tf-time-script').click(),350);};
  $('tf-script').addEventListener('input', () => { $('tf-word-count').textContent = `${countWords($('tf-script').value).toLocaleString()} words`; if(starting?.talking_flyer?.script&&$('tf-script').value!==starting.talking_flyer.script){requirementState.confirmed=false;$('tf-requirements-confirmed').checked=false;reqStatus('Script changed. Review the existing production requirements; none have been removed.');persistRequirements();}invalidatePlan(true); queueNarrationTiming(); queueScriptComparison(); });
  $('tf-clear-script').addEventListener('click', () => { $('tf-script').value = ''; $('tf-script').dispatchEvent(new Event('input')); $('tf-timing').hidden = true; $('tf-script').focus(); });
  $('tf-wpm').addEventListener('change', () => { $('tf-custom-wpm-wrap').hidden = $('tf-wpm').value !== 'custom'; invalidatePlan(true); queueNarrationTiming(); });
  $('tf-custom-wpm').addEventListener('input',()=>{invalidatePlan(true);queueNarrationTiming();});
  $('tf-max-clip-duration').addEventListener('change', () => { $('tf-custom-duration-wrap').hidden = $('tf-max-clip-duration').value !== 'custom'; invalidatePlan(); });
  $('tf-custom-duration').addEventListener('input', invalidatePlan);
  $('tf-reserved').addEventListener('input', invalidatePlan);
  $('tf-time-script').addEventListener('click', async () => {
    if (!$('tf-script').value.trim()) { message('Enter a script before calculating narration timing.', 'error'); $('tf-script').focus(); return; }
    try { message('Calculating narration timing…'); const data = await api(root.dataset.narrationUrl, {text:$('tf-script').value, wpm:wpm()}); state.narration = data.data; renderTiming(data.data); message('Narration timing is ready.', 'success'); $('tf-plan-clips').disabled = false; invalidateEstimate(); if(continueAfterTiming){continueAfterTiming=false;state.busy=false;$('tf-next').disabled=false;await advanceStage();} }
    catch (error) { continueAfterTiming=false;state.busy=false;$('tf-next').disabled=false; message(error.message, 'error'); }
  });
  async function calculateClipPlan() {
    const script = $('tf-script').value.trim(), options = selectedDurations(), reserved = $('tf-reserved').value || '0';
    if (!script) { message('Enter a script before planning clips.', 'error'); return false; }
    if (!options.length || !Number.isInteger(options[0]) || options[0] < 1 || options[0] > 600) { message('Choose a maximum clip duration from 1 to 600 seconds.', 'error'); return false; }
    if (!state.narration || state.narration.wpm !== Number(wpm())) {
      try { message('Calculating narration timing…'); const timed = await api(root.dataset.narrationUrl, {text:script, wpm:wpm()}); state.narration = timed.data; renderTiming(timed.data); }
      catch (error) { message(error.message, 'error'); return false; }
    }
    try {
      message('Planning clips and checking script segments…');
      const data = await api(root.dataset.clipUrl, {narration:script, wpm:wpm(), clip_options:options.map((duration_seconds) => ({duration_seconds, reserved_seconds:reserved})), segmentation:{sentence_boundary_preference:true, sentence_boundary_tolerance:0.2}});
      if (!data.validation?.is_valid||!Array.isArray(data.clips)||data.clips.length<1||data.clips.length>100) throw new Error('The server could not validate a complete 1–100 clip narration assignment.');
      state.plan = data; state.planIsDraft=false; renderPlan(data); renderClipAssignments(); invalidateEstimate(); message('Your clip plan is ready. Review each segment below.', 'success'); return true;
    } catch (error) { state.plan = null; message(error.message, 'error'); return false; }
  }
  $('tf-plan-clips').addEventListener('click', calculateClipPlan);
  function renderPlan(data,{draft=false}={}) {
    const p = data.plan, narration = data.narration;
    $('tf-timing').hidden = false; renderTiming(narration);
    $('tf-plan-summary').innerHTML = `${draft?'<p class="tf-help">Draft plan used to calculate operation estimates. Review or change these clips in Video Generation &amp; Animation.</p>':''}<div><strong>${p.clip_count}</strong><span>${draft?'draft clips':'planned clips'}</span></div><div><strong>${p.total_speech_duration_seconds}s</strong><span>total narration time</span></div><div><strong>${p.total_generated_duration_seconds}s</strong><span>maximum generated time</span></div><div><strong>${p.total_reserved_duration_seconds}s</strong><span>reserved time</span></div><div><strong>${p.total_usable_narration_duration_seconds}s</strong><span>narration capacity</span></div><div><strong>${p.total_unused_narration_duration_seconds}s</strong><span>unused narration capacity</span></div>`;
    $('tf-plan-summary').hidden = false;
    $('tf-clips').innerHTML = data.clips.map((clip) => `<article class="tf-clip"><div class="tf-clip-heading"><b>Clip ${clip.sequence_number}</b><span>${clip.speech_duration_seconds}s narration · up to ${clip.generated_duration_seconds}s generated</span></div><p>${safe(clip.narration_text)}</p><small>${clip.word_count} words · ${clip.reserved_duration_seconds}s reserved · ${clip.usable_narration_duration_seconds}s capacity · ${clip.unused_narration_duration_seconds}s remaining</small></article>`).join('');
  }
  let continueAfterTiming=false;
  async function advanceStage() {
    if(state.busy)return;
    const current=state.step;
    if(current===0&&!requirementState.ready){message('Loading the production breakdown. Please wait a moment.','warning');return;}
    if(current===0&&!state.narration){if(!$('tf-script').value.trim()){message('Enter a script before continuing.','error');$('tf-script').focus();return;}state.busy=true;$('tf-next').disabled=true;continueAfterTiming=true;$('tf-time-script').click();return;}
    state.busy=true;$('tf-next').disabled=true;$('tf-skip-stage').disabled=true;
    try {
      if(current===0&&!hasValidClipPlan()){
        const draftDuration=$('tf-max-clip-duration').value==='custom'?Number($('tf-custom-duration').value):Number($('tf-max-clip-duration').value);
        if(!draftDuration){message('Choose a preferred clip duration before estimating operation costs.','error');return;}
        message(`Preparing a draft clip plan using ${draftDuration} seconds per clip so the server can estimate the production stages. You can revise it in Video & Clips.`);
        if(!await calculateClipPlan())return;
      }
      if(current===3&&!hasValidClipPlan()){if(!await calculateClipPlan())return;}
      if(hasValidClipPlan()&&lastEstimatedRevision!==estimateRevision){if(estimateTimer)clearTimeout(estimateTimer);if(!await refreshOperationEstimates()){message('The current operation estimate could not be returned. Review the estimate message before continuing.','error');return;}message('The operation estimate is ready to review. Select Next again when you are ready to continue.','success');return;}
      step(current+1);
    } finally {state.busy=false;$('tf-next').disabled=false;$('tf-skip-stage').disabled=false;}
  }
  $('tf-next').addEventListener('click',advanceStage);
  $('tf-previous').addEventListener('click',()=>step(state.step-1));
  $('tf-skip-stage').addEventListener('click',async()=>{if(state.busy)return;const ids=['script_creative_development','image_visual_assets','voice_audio_production','video_generation_animation','editing_finishing','project_cost_assumptions']; if(state.step===3&&!hasValidClipPlan()){message('A valid clip plan is required to keep Talking Flyer script segments consistent.', 'error');return;}state.busy=true;$('tf-next').disabled=true;$('tf-skip-stage').disabled=true;try{const current=state.step,stageId=ids[current],currentMode=workflow?.getStages().find((row)=>row.stage_id===stageId)?.selection_mode;if(stageId&&currentMode!=='skip'){setStageMode(stageId,'skip');invalidateEstimate();}if(hasValidClipPlan()&&lastEstimatedRevision!==estimateRevision){if(estimateTimer)clearTimeout(estimateTimer);if(!await refreshOperationEstimates()){message('The current operation estimate could not be returned. Review the estimate message before continuing.','error');return;}message('The skipped-stage estimate is ready to review. Select the stage control again when you are ready to continue.','success');return;}if(current===5)step(6);else step(current+1);}finally{state.busy=false;$('tf-next').disabled=false;$('tf-skip-stage').disabled=false;}});

  const specialtyBoxes = [...document.querySelectorAll('#tf-specialty-choices input[type="checkbox"]')];
  specialtyBoxes.forEach((input) => input.addEventListener('change', () => { if (input.checked) createGroup(input.value, input.nextElementSibling.textContent.trim()); else removeGroup(input.value); renderToolOptions(); renderClipAssignments(); invalidateEstimate(); }));
  renderToolOptions();
  $('tf-audio-approach').addEventListener('change',(event)=>{
    const selector=document.querySelector('[data-stage-mode-selector="voice_audio_production"]');
    if(event.target.value==='manual')selector.value='manual';
    else if(event.target.value==='existing')selector.value='skip';
    else if(event.target.value==='separate')selector.value='tool';
    setStageMode('voice_audio_production',selector.value);invalidateEstimate();
  });
  $('tf-currency').addEventListener('change',invalidateEstimate);
  $('tf-final-duration').addEventListener('input',invalidateEstimate);
  ['tf-revision-rounds','tf-future-refinement-description','tf-future-refinement-rounds'].forEach((id)=>$(id).addEventListener('input',()=>{invalidateEstimate();queueScriptComparison();}));
  createGroup('scriptwriting-creative-development', 'Scriptwriting and creative development', {script:true});
  queueScriptComparison();
  function removeGroup(slug) { state.groups.get(slug)?.element.remove(); state.groups.delete(slug); }
  function makeSelect(id, label) { return `<div class="tf-select-field"><label for="${id}">${label} <span aria-hidden="true" class="tf-required-mark">*</span><span class="tf-sr-only"> (required for a priced estimate)</span></label><select id="${id}" disabled required><option value="">Choose ${label.toLowerCase()}</option></select></div>`; }
  function createGroup(slug, name, options={}) {
    if (state.groups.has(slug)) return;
    const id = `${options.script?'script-':''}${slug.replace(/[^a-z0-9-]/g, '-')}`;
    const article = document.createElement('article'); article.className = 'tf-catalogue-group'; article.innerHTML = `<h3>${safe(name)}</h3><p class="tf-group-status">Loading active providers…</p><label>Production stage<select data-group-stage>${(window.ProductionWorkflow?.stageOptions()||[]).map((x)=>`<option value="${safe(x.value)}" ${x.value==='video_generation_animation'?'selected':''}>${safe(x.label)}</option>`).join('')}</select></label><div class="tf-select-grid">${makeSelect(`tf-provider-${id}`, 'Provider')}${makeSelect(`tf-offering-${id}`, 'Offering')}${makeSelect(`tf-route-${id}`, 'Access route')}${makeSelect(`tf-plan-${id}`, 'Subscription plan (optional)')}${makeSelect(`tf-model-${id}`, 'Model version')}</div><div class="tf-config-fields" id="tf-config-${id}"></div><div class="tf-price-choice" id="tf-price-${id}"></div><label data-generation-wrap hidden>Estimated billable generation requests<input type="number" min="1" step="1" value="1" data-generation-requests><small data-generation-help>Defaults to one request per assigned clip. Change only when your planned request count differs.</small></label>`;
    $('tf-selection-groups').append(article); if(options.script){$('tf-script-selection').append(article);article.querySelector('[data-group-stage]').closest('label').hidden=true;article.querySelector('[data-generation-wrap]').hidden=true;} const group = {slug, id, name, element:article, model:null, config:{}, billingQuantities:{}, scriptQuantities:{historical_initial:{},historical_revisions:{},future_refinement:{}}, route:null, plan:null, prices:[], capabilities:[], stageId:options.script?'script_creative_development':'video_generation_animation', isScript:Boolean(options.script)}; state.groups.set(slug, group);
    article.querySelector('[data-group-stage]').addEventListener('change',(e)=>{group.stageId=e.target.value;invalidateEstimate();});
    const provider = $(`tf-provider-${id}`), offering = $(`tf-offering-${id}`), route = $(`tf-route-${id}`), plan = $(`tf-plan-${id}`), model = $(`tf-model-${id}`);
    group.providersReady=getJson(root.dataset.providersUrl.replace('__specialty__', encodeURIComponent(slug))).then((data) => { fillSelect(provider, data.results, 'id', 'name', 'Choose provider'); if (!data.results.length) status(group, 'No active providers are configured for this specialty.'); }).catch((e) => {status(group,e.message);return null;});
    provider.addEventListener('change', async () => {
      group.model=null; group.config={}; group.route=null; group.plan=null; clearAfter(provider); renderClipAssignments();
      if (!provider.value) return;
      try { const query = new URLSearchParams({specialty:slug, provider:provider.options[provider.selectedIndex].dataset.slug}); const data = await getJson(`${root.dataset.offeringsUrl}?${query}`); fillSelect(offering, data.results, 'id', 'name', 'Choose offering'); status(group, data.results.length ? 'Choose the access route and model supported by this offering.' : 'No active offerings match this specialty and provider.'); }
      catch (e) { status(group,e.message); }
      invalidateEstimate();
    });
    offering.addEventListener('change', async () => {
      group.model=null; group.route=null; group.plan=null; clearSelect(route,'Choose access route'); clearSelect(plan,'Choose subscription plan (optional)'); clearSelect(model,'Choose model version'); $(`tf-config-${id}`).replaceChildren(); $(`tf-price-${id}`).replaceChildren(); renderClipAssignments();
      if (!offering.value) return;
      try {
        const params = new URLSearchParams({specialty:slug, offering:offering.value});
        const routes = await getJson(`${root.dataset.routesUrl}?${params}`);
        fillSelect(route,routes.results,'id','name',routes.results.length?'Choose access route':'No active access routes configured');
        if (routes.results.length) route.value=routes.results[0].id;
        group.route=route.value || null;
        await loadPlans();
        await loadModels(); status(group, 'Only active model versions linked to this offering are shown.');
      } catch(e) { status(group,e.message); }
      invalidateEstimate();
    });
    route.addEventListener('change', () => { group.route=route.value || null; group.plan=null; loadPlans().catch((e)=>status(group,e.message)); renderClipAssignments(); loadModels().catch((e)=>status(group,e.message)); invalidateEstimate(); });
    plan.addEventListener('change', () => { group.plan=plan.value || null; invalidateEstimate(); });
    model.addEventListener('change', () => { group.model=null; group.config={}; $(`tf-config-${id}`).replaceChildren(); $(`tf-price-${id}`).replaceChildren(); renderClipAssignments(); if(model.value) loadModelDetails(group, model.value).catch((e)=>status(group,e.message)); invalidateEstimate(); });
    async function loadModels() {
      group.model=null; clearSelect(model,'Loading model versions…');
      const params = new URLSearchParams({specialty:slug, provider:provider.options[provider.selectedIndex].dataset.slug, offering:offering.value, stage:group.stageId, calculator_type:'talking_flyer'}); if(route.value) params.set('access_route',route.value);
      const data=await getJson(`${root.dataset.modelsUrl}?${params}`);
      const modelRows=group.stageId==='voice_audio_production'?data.results.filter(isVoiceOutputModel):data.results;
      model.innerHTML='<option value="">Choose model version</option>'+modelRows.map((item)=>`<option value="${safe(item.id)}" data-slug="${safe(item.slug)}" data-model-provider="${safe(item.provider.slug)}" data-version="${safe(item.version)}" data-workflows="${safe(JSON.stringify(item.workflows||[]))}">${safe(item.name)} · ${safe(item.version)}</option>`).join('');model.disabled=false;
      if(!modelRows.length) status(group,'No active voice-generation model versions are configured for this offering and route.');
    }
    async function loadPlans() {
      const params=new URLSearchParams({specialty:slug,offering:offering.value});
      const data=await getJson(`${root.dataset.plansUrl}?${params}`);
      fillSelect(plan,data.results,'id','name','No subscription plan for this route');
      group.plan=null;
    }
    group.restoreSelection=async(selection)=>{
      await group.providersReady;
      provider.value=selection.provider_id;
      const providerSlug=provider.options[provider.selectedIndex]?.dataset.slug;if(!providerSlug)throw new Error('The saved writing provider is no longer active.');
      const offeringData=await getJson(`${root.dataset.offeringsUrl}?${new URLSearchParams({specialty:slug,provider:providerSlug})}`);
      fillSelect(offering,offeringData.results,'id','name','Choose offering');offering.value=selection.offering_id;
      const routeData=await getJson(`${root.dataset.routesUrl}?${new URLSearchParams({specialty:slug,offering:offering.value})}`);
      fillSelect(route,routeData.results,'id','name','Choose access route');route.value=selection.access_route_id||'';group.route=route.value||null;
      await loadPlans();plan.value=selection.subscription_plan_id||'';group.plan=plan.value||null;
      const params=new URLSearchParams({specialty:slug,provider:providerSlug,offering:offering.value,stage:group.stageId,calculator_type:'talking_flyer'});if(group.route)params.set('access_route',group.route);
      const modelData=await getJson(`${root.dataset.modelsUrl}?${params}`);
      const modelRows=group.stageId==='voice_audio_production'?modelData.results.filter(isVoiceOutputModel):modelData.results;
      model.innerHTML='<option value="">Choose model version</option>'+modelRows.map((item)=>`<option value="${safe(item.id)}" data-slug="${safe(item.slug)}" data-model-provider="${safe(item.provider.slug)}" data-version="${safe(item.version)}" data-workflows="${safe(JSON.stringify(item.workflows||[]))}">${safe(item.name)} · ${safe(item.version)}</option>`).join('');model.disabled=false;model.value=selection.video_model_id;
      if(!model.value)throw new Error('The saved writing model is no longer available for this specialty, offering and access route.');
      await loadModelDetails(group,model.value);
      const selectedPrice=group.prices.find((price)=>String(price.id)===String(selection.pricing_record_id||''));
      group.model.workflow=selection.workflow_slug||selectedPrice?.workflow||group.model.workflow;
      prepareModelCapabilities(group);
      const selectedConfiguration=Object.keys(selection.configuration||{}).length
        ?selection.configuration
        :selectedPrice?.configuration||{};
      renderConfigurations(group,selectedConfiguration);
      renderPriceChoice(group);
      if(selection.pricing_record_id){
        const priceSelect=$(`tf-price-select-${group.id}`);
        if(!priceSelect||![...priceSelect.options].some((option)=>option.value===String(selection.pricing_record_id))){
          throw new Error('The selected price workflow or configuration is not available for this model and route.');
        }
        priceSelect.value=String(selection.pricing_record_id);
        priceSelect.dispatchEvent(new Event('change'));
      }
      if(selection.script_usage_assumptions)group.scriptQuantities=selection.script_usage_assumptions;
      if(group.plan)plan.value=group.plan;
    };
  }
  function status(group, text) { group.element.querySelector('.tf-group-status').textContent=text; }
  function clearSelect(select, placeholder) { select.innerHTML=`<option value="">${safe(placeholder)}</option>`; select.disabled=true; }
  function clearAfter(select) { const group=[...state.groups.values()].find((candidate)=>$(`tf-provider-${candidate.id}`)===select); if(!group)return; for(const prefix of ['offering','route','plan','model']) clearSelect($(`tf-${prefix}-${group.id}`),`Choose ${prefix}`); $(`tf-config-${group.id}`).replaceChildren(); $(`tf-price-${group.id}`).replaceChildren(); }
  function fillSelect(select, rows, valueKey, labelKey, placeholder) { select.innerHTML=`<option value="">${safe(placeholder)}</option>`+rows.map((item)=>`<option value="${safe(item[valueKey])}" data-slug="${safe(item.slug || '')}">${safe(typeof labelKey==='function'?labelKey(item):item[labelKey])}</option>`).join(''); select.disabled=false; }
  async function loadModelDetails(group, modelId) {
    const select=$(`tf-model-${group.id}`), option=select.options[select.selectedIndex], providerSlug=option.dataset.modelProvider, modelSlug=option.dataset.slug;
    const capsUrl=root.dataset.capabilitiesTemplate.replace('__provider__',encodeURIComponent(providerSlug)).replace('__model__',encodeURIComponent(modelSlug));
    const query=new URLSearchParams({version:option.dataset.version || option.textContent.split('·').pop().trim()});
    const [capData, priceData]=await Promise.all([getJson(`${capsUrl}?${query}`),getJson(`${root.dataset.pricingUrl}?video_model_id=${encodeURIComponent(modelId)}${group.route?`&access_route=${encodeURIComponent(group.route)}`:''}`)]);
    const workflows=JSON.parse(option.dataset.workflows||'[]');
    group.model={id:modelId,provider:providerSlug,slug:modelSlug,version:query.get('version'), workflow:workflows[0]?.slug || '', name:option.textContent.split('·')[0].trim()};
    if(!group.isScript)group.element.querySelector('[data-generation-wrap]').hidden=false;
    group.element.querySelector('[data-generation-requests]').addEventListener('input',(event)=>{event.target.dataset.touched='true';invalidateEstimate();});
    setStageMode(group.stageId,'tool');
    group.allCapabilities=capData.capabilities||[];
    group.prices=(priceData.results||[]).filter((p)=>group.route ? p.access_route?.id===group.route : !p.access_route);
    prepareModelCapabilities(group);
    group.config={};
    renderConfigurations(group); renderPriceChoice(group); status(group, group.capabilities.length?'Choose verified supported settings for this model version.':'This model has no verified configuration choices available.');
    renderClipAssignments(); invalidateEstimate();
  }
  function prepareModelCapabilities(group) {
    const capabilities=group.allCapabilities.filter((capability)=>!capability.workflow||capability.workflow===group.model.workflow);
    group.capabilities=capabilities.filter((capability)=>capability.configuration?.selectable &&
      ['select','number','boolean'].includes(capability.configuration.input_type));
    const pricedAudioModes=[...new Set(group.prices.map((price)=>price.configuration?.audio_mode).filter(Boolean))];
    const verifiedAudioModes=new Set(capabilities.filter((capability)=>capability.status==='supported'&&
      capability.evidence?.some((evidence)=>evidence.status==='current'&&
        ['officially_documented','tested'].includes(evidence.classification)&&evidence.verified_at))
      .map((capability)=>capability.key));
    const selectableAudioModes=pricedAudioModes.filter((mode)=>verifiedAudioModes.has(mode));
    if(selectableAudioModes.length){
      group.capabilities.push({key:'audio_mode',label:'Audio mode',configuration:{
        input_type:'select',allowed_values:selectableAudioModes,selectable:true
      }});
    }
  }
  function renderConfigurations(group, initialConfiguration={}) {
    const target=$(`tf-config-${group.id}`);
    target.innerHTML=group.capabilities.map((cap)=>{
      const conf=cap.configuration, id=`tf-conf-${group.id}-${cap.key}`;
      if(conf.input_type==='select') return `<div class="tf-select-field"><label for="${id}">${safe(cap.label)}</label><select id="${id}" data-config-key="${safe(cap.key)}"><option value="">Use default (if priced)</option>${conf.allowed_values.map((v)=>`<option value="${safe(v)}" ${String(initialConfiguration[cap.key]??'')===String(v)?'selected':''}>${safe(cap.key==='audio_mode'?String(v).replaceAll('_',' '):v)}</option>`).join('')}</select></div>`;
      if(conf.input_type==='boolean') return `<label class="tf-boolean"><input type="checkbox" id="${id}" data-config-key="${safe(cap.key)}" ${initialConfiguration[cap.key]===true?'checked':''}><span>${safe(cap.label)}</span></label>`;
      return `<div class="tf-select-field"><label for="${id}">${safe(cap.label)}${cap.unit?` (${safe(cap.unit)})`:''}</label><input id="${id}" type="number" data-config-key="${safe(cap.key)}" min="${safe(conf.minimum_value??'')}" max="${safe(conf.maximum_value??'')}" step="any" value="${safe(initialConfiguration[cap.key]??'')}"></div>`;
    }).join('');
    target.querySelectorAll('[data-config-key]').forEach((el)=>el.addEventListener('change',()=>{group.config=readConfig(group); renderPriceChoice(group);invalidateEstimate();}));
    group.config=readConfig(group);
  }
  function readConfig(group) { const data={}; $(`tf-config-${group.id}`).querySelectorAll('[data-config-key]').forEach((el)=>{ if(el.type==='checkbox'){if(el.checked)data[el.dataset.configKey]=true;} else if(el.value!=='')data[el.dataset.configKey]=el.type==='number'?String(el.value):el.value; });return data; }
  function renderPriceChoice(group) {
    group.config=readConfig(group); const box=$(`tf-price-${group.id}`), matching=group.prices.filter((p)=>(!p.workflow||p.workflow===group.model.workflow) && Object.entries(p.configuration||{}).every(([k,v])=>String(group.config[k]??'')===String(v)) && Object.keys(p.configuration||{}).length===Object.keys(group.config).filter((k)=>group.config[k]!==undefined).length);
    if(!matching.length){box.innerHTML='<p class="tf-empty">No current price is configured for this access route and selected configuration. The estimate will be marked incomplete if you continue.</p>';group.priceId=null;return;}
    const priceLabel=(p)=>`${p.method.replaceAll('_',' ')} · ${p.method==='formula'?(p.formula_spec?.components||[]).map((component)=>`${component.label||component.quantity_key}: ${component.rate} ${p.currency} per ${component.billing_unit||'1'} ${component.unit||'unit'}`).join('; ')||'formula price details unavailable':`${p.rate} ${p.currency} per ${p.unit}`} · ${p.record_kind}${p.promotion_label?` (${p.promotion_label})`:''} · ${p.verification_status}`;
    box.innerHTML=`<label for="tf-price-select-${group.id}">${group.isScript?'Catalogue pricing option':'Pricing record'} <span aria-hidden="true" class="tf-required-mark">*</span><span class="tf-sr-only"> (required for a priced estimate)</span></label><select id="tf-price-select-${group.id}" required>${matching.map((p)=>`<option value="${safe(p.id)}">${safe(priceLabel(p))}</option>`).join('')}</select>${group.isScript?'<details class="tf-advanced-pricing"><summary>Advanced usage assumptions (optional)</summary><p class="tf-help">The estimate uses the supplied script as the basis for estimated input and output tokens. Replace these estimates only when you know actual quantities.</p><div data-formula-quantities></div></details>':'<div data-formula-quantities></div>'}`;
    group.priceId=matching[0].id;
    const priceSelect=$(`tf-price-select-${group.id}`);
    if(!priceSelect){group.priceId=null;throw new Error('Pricing selection could not be displayed. Reload the page and try again.');}
    const syncRequestControl=()=>{const pricing=matching.find((item)=>String(item.id)===(priceSelect.value||''));const requestInput=group.element.querySelector('[data-generation-requests]');if(requestInput){const generationPriced=['fixed_generation','credits_per_generation'].includes(pricing?.method);requestInput.disabled=!generationPriced;if(group.element.querySelector('[data-generation-help]'))group.element.querySelector('[data-generation-help]').textContent=generationPriced?'Set the number of requests planned for this model; it may differ from assigned clips.':'For duration and formula pricing, requests must match assigned clips; per-request quantities are derived from the clip plan.';}if(group.isScript)renderScriptQuantityFields(group,pricing);else renderFormulaQuantityFields(group,pricing);};
    syncRequestControl();priceSelect.addEventListener('change',(e)=>{group.priceId=e.target.value;syncRequestControl();invalidateEstimate();});
  }
  function renderFormulaQuantityFields(group, pricing) {
    const target=group.element.querySelector('[data-formula-quantities]');
    if(!target)return;
    group.billingQuantities={};
    if(pricing?.method!=='formula'||!pricing.formula_spec){target.replaceChildren();return;}
    const visible=(pricing.formula_spec.components||[]).filter((component)=>!['generated_seconds','generation_requests'].includes(component.quantity_key));
    target.innerHTML=visible.map((component)=>{
      const label=component.label||component.quantity_key.replaceAll('_',' ');
      const unit=component.unit||'unit';
      const timing=component.per_attempt?'per request/attempt':'total for this selected model component';
      const required=component.optional?'Optional; leave blank when unused.':'Required for a complete estimate.';
      const rate=`Rate: ${component.rate} ${pricing.currency} per ${component.billing_unit||'1'} ${unit}. ${required} Enter quantity ${timing}.`;
      return `<label class="tf-select-field">${safe(label)} (${safe(unit)})<input type="number" min="0" step="any" data-billing-quantity="${safe(component.quantity_key)}" value="${safe(group.billingQuantities[component.quantity_key]||'')}"><small>${safe(rate)}</small></label>`;
    }).join('');
    if(Number(pricing.formula_spec.minimum_charge||0)>0)target.insertAdjacentHTML('beforeend',`<p class="tf-help">Minimum formula charge: ${safe(pricing.formula_spec.minimum_charge)} ${safe(pricing.currency)}${pricing.formula_spec.minimum_charge_per_attempt?' per request/attempt':''}.</p>`);
    target.querySelectorAll('[data-billing-quantity]').forEach((input)=>input.addEventListener('input',()=>{
      const key=input.dataset.billingQuantity;
      if(input.value==='')delete group.billingQuantities[key];else group.billingQuantities[key]=input.value;
      invalidateEstimate();
    }));
  }
  function renderScriptQuantityFields(group,pricing){
    const target=group.element.querySelector('[data-formula-quantities]');if(!target)return;group.scriptQuantities=group.scriptQuantities||{historical_initial:{},historical_revisions:{},future_refinement:{}};
    if(pricing?.method!=='formula'||!pricing.formula_spec){target.innerHTML='<p class="tf-help">This catalogue price is charged per generation. The estimate uses one initial request and the revision counts entered above.</p>';return;}
    const fields=(pricing.formula_spec.components||[]).filter((component)=>!['generation_requests','generated_seconds'].includes(component.quantity_key));
    const sections=[['historical_initial','Initial script generation'],['historical_revisions','Historical revisions'],['future_refinement','Additional refinement']];
    target.innerHTML=sections.map(([section,label])=>`<fieldset class="tf-script-usage" data-script-usage="${section}"><legend>${label}</legend>${fields.map((component)=>{const key=component.quantity_key,approx=/input_tokens/.test(key)?'Estimate from brief and context':/output_tokens/.test(key)?'Estimate from script length':'Optional catalogue quantity';return `<label>${safe(component.label||key.replaceAll('_',' '))} (${safe(component.unit)})<input type="number" min="0" step="any" data-script-quantity="${safe(key)}" value="${safe(group.scriptQuantities[section][key]||'')}" placeholder="${safe(approx)}"><small>Catalogue rate: ${safe(component.rate)} ${safe(pricing.currency)} per ${safe(component.billing_unit||'1')} ${safe(component.unit)}${component.optional?' · optional; blank means none recorded':''}.</small></label>`;}).join('')}</fieldset>`).join('');
    target.querySelectorAll('[data-script-quantity]').forEach((input)=>input.addEventListener('input',()=>{const section=input.closest('[data-script-usage]').dataset.scriptUsage,key=input.dataset.scriptQuantity;if(input.value==='')delete group.scriptQuantities[section][key];else group.scriptQuantities[section][key]=input.value;invalidateEstimate();}));
  }
  function renderToolOptions() {
    document.querySelectorAll('[data-tool-stage]').forEach(async(target)=>{
      const stageId=target.dataset.toolStage;
      const oldProviderFilter=target.querySelector('[data-tool-provider-filter]')?.value||'';
      let catalogue;
      try { catalogue=await getJson(`${root.dataset.stageCatalogueUrl}?calculator_type=talking_flyer&stage_id=${encodeURIComponent(stageId)}`); }
      catch(error) { target.innerHTML=`<p class="tf-empty">Could not load the ${safe(stageId)} catalogue: ${safe(error.message)} You can enter a manual stage cost or skip this stage.</p>`;return; }
      const matches=(catalogue.tools||[]).filter((tool)=>!isExcludedCatalogueTool(tool));
      const models=(catalogue.models||[]).filter((model)=>!isExcludedCatalogueTool(model));
      const stageModels=stageId==='voice_audio_production'?models.filter(isVoiceOutputModel):models;
      toolsData=[...new Map([...toolsData,...matches].map((tool)=>[tool.id,tool])).values()].filter((tool)=>!isExcludedCatalogueTool(tool));
      if(!matches.length&&!stageModels.length){target.innerHTML=`<p class="tf-empty">Catalogue coverage is missing for ${safe(catalogue.stage_name)}. Enter a manual stage cost, continue without a tool, or skip this stage.</p>`;return;}
      const pricingLabel=(status)=>status==='verified'?'priced and verified':status==='partially_verified'?'price available, partially verified':'price missing';
      const providerOptions=[...new Map(matches.map(tool=>[tool.provider_id,tool.provider])).entries()];
      const providerFilter=providerOptions.length>1?`<label class="tf-tool-provider-filter">Filter tools by provider<select data-tool-provider-filter><option value="">All providers</option>${providerOptions.map(([id,name])=>`<option value="${safe(id)}">${safe(name)}</option>`).join('')}</select></label>`:'';
      const modelOptions=stageModels.flatMap((model)=>{
        const routes=model.routes||[];
        if(!routes.length)return [{model,route:null,price:(model.pricing||[]).find(price=>!price.access_route)||null}];
        return routes.flatMap(route=>{
          const prices=(model.pricing||[]).filter(price=>price.access_route?.id===route.id);
          return prices.length?prices.map(price=>({model,route,price})):[{model,route,price:null}];
        });
      });
      const modelNote=stageModels.length?`<details class="tf-model-comparison"><summary>Compare catalogue models and access routes</summary><div class="tf-comparison-scroll"><table class="tf-script-comparison-table"><thead><tr><th>Select</th><th>Provider / model</th><th>Workflow</th><th>Configuration</th><th>Offering / access route</th><th>Billing and price</th><th>Verification</th></tr></thead><tbody>${modelOptions.map((option,index)=>{
        const {model,route,price}=option;
        const priceText=price?.method==='formula'?(price.formula_spec?.components||[]).map(component=>
          `${component.quantity_key}: ${component.rate} ${price.currency} per ${component.billing_unit||'1'} ${component.unit||'unit'}`).join('; ')
          :price?`${price.rate??'Price unavailable'} ${price.currency||''} per ${price.unit||price.method}`:'Price unavailable';
        const configurationText=price?.configuration&&Object.keys(price.configuration).length
          ?Object.entries(price.configuration).map(([key,value])=>`${key.replaceAll('_',' ')}: ${value}`).join(' · ')
          :'Provider default';
        const canSelect=Boolean(route&&route.offering_id&&route.specialties?.length&&price?.id);
        const selectedModel=stageId==='image_visual_assets'
          ?Object.values(requirementState.catalogue_selections).some(selection=>selection.entity_type==='model'&&
            String(selection.entity_id)===String(model.id)&&String(selection.access_route_id||'')===String(route?.id||'')&&
            String(selection.pricing_record_id||'')===String(price?.id||''))
          :[...state.groups.values()].some(group=>group.model?.id===model.id&&
            group.route===route?.id&&group.priceId===price?.id);
        const selectLabel=selectedModel?'Selected':stageId==='image_visual_assets'?'Use for assets':'Select';
        return `<tr class="${selectedModel?'is-selected':''}"><td><button type="button" class="tf-button tf-button-small" data-select-stage-model="${index}" ${canSelect?'':'disabled'}>${selectLabel}</button></td><td><strong>${safe(model.provider)}</strong><br>${safe(model.name)} ${safe(model.version)}</td><td>${safe(price?.workflow||'Provider default')}</td><td>${safe(configurationText)}</td><td>${safe(route?.offering||'Offering unavailable')}<br>${safe(route?.name||'No active access route')}<br><small>${safe(route?.route_type||'route type unavailable')} · ${safe(route?.pricing_method||'pricing method unavailable')}</small></td><td>${safe(priceText)}</td><td>${safe(price?.verification_status||model.verification_status||'verification unavailable')}<br><small>${safe(model.pricing_status||'pricing status unavailable')}</small></td></tr>`;
      }).join('')}</tbody></table></div></details>`:'';
      const editingToolNote=stageId==='editing_finishing'&&matches.length
        ?`<div class="tf-comparison-scroll"><table class="tf-operation-price-table tf-editing-comparison-table"><thead><tr><th>Select</th><th>Provider / offering</th><th>Editing tool / activities</th><th>Billing and verified price</th><th>Usage quantity</th><th>Estimated item cost</th><th>Verification</th></tr></thead><tbody>${matches.flatMap((tool)=>{
            const prices=tool.pricing||[];
            return prices.length?prices.map((price)=>({tool,price})):[{tool,price:null}];
          }).map((option,rowIndex)=>{
            const {tool,price}=option;
            const isUsage=price?.cost_type==='usage';
            const isSubscription=price?.cost_type==='subscription';
            const rate=price?`${Number(price.rate||0).toFixed(8)} ${price.currency} per ${safe(price.unit||price.method).replaceAll('_',' ')}`:'Price unavailable';
            const estimated=isSubscription
              ?(Number(price.rate||0)>0?'Subscription allocation required':`0.00 ${safe(price.currency)}`)
              :isUsage?(()=>{
                const quantity=1;
                const amount=price.method==='per_1000_units'
                  ?Number(price.rate||0)*quantity/1000
                  :Number(price.rate||0)*quantity;
                return `<span data-editing-estimate-tool="${safe(tool.id)}" data-editing-estimate-price="${safe(price.id)}">${amount.toFixed(8)} ${safe(price.currency)}</span>`;
              })():'Estimate unavailable';
            return `<tr data-editing-row-tool="${safe(tool.id)}" data-editing-row-price="${safe(price?.id||'')}"><td><input type="radio" name="tf-editing-option" data-editing-select="${rowIndex}" ${price?'':'disabled'} aria-label="Select ${safe(tool.provider)} ${safe(tool.name)}"></td><td><strong>${safe(tool.provider)}</strong><br>${safe(tool.offering_name||'Offering unavailable')}</td><td><strong>${safe(tool.name)}</strong><br><small>${safe(tool.activities.join(', ')||'Editing service')}</small></td><td>${safe(rate)}<br><small>${safe(price?.name||'No effective price')}</small></td><td>${isUsage?`<input type="number" min="0" step="any" value="1" data-editing-quantity="${safe(tool.id)}" aria-label="Usage quantity for ${safe(tool.name)}"><small>${safe(price.unit||'units')}</small>`:isSubscription?'<small>Allocated subscription access</small>':'<small>Not available</small>'}</td><td>${estimated}</td><td>${safe(price?.verification_status||tool.verification_status||'verification unavailable')}</td></tr>`;
          }).join('')}</tbody></table></div>`
        :'';
      const toolNote=stageId==='editing_finishing'?editingToolNote:(matches.length?`<div class="tf-comparison-list">${matches.map((tool)=>`<article data-tool-provider="${safe(tool.provider_id)}"><h4>${safe(tool.provider)} · ${safe(tool.offering_name||'Offering not recorded')}</h4><p><strong>${safe(tool.name)}</strong> · ${pricingLabel(tool.pricing_status)}</p>${tool.pricing?.length?tool.pricing.map(price=>`<p>${safe(price.rate)} ${safe(price.currency)} per ${safe(price.unit||price.method)} · ${safe(price.verification_status||'verification unavailable')}</p>`).join(''):'<p>Pricing incomplete: no effective price is recorded.</p>'}<p>${safe(tool.activities.join(', '))}</p><p>Choose this option using its checkbox below.</p></article>`).join('')}</div>`:'');
      const editingOptions=stageId==='editing_finishing'?matches.flatMap((tool)=>{
        const prices=tool.pricing||[];
        return prices.length?prices.map((price)=>({tool,price})):[{tool,price:null}];
      }):[];
      target.innerHTML=providerFilter+modelNote+toolNote+matches.map((tool)=>{
        const prices=tool.pricing||[], subs=prices.filter((p)=>p.cost_type==='subscription'), usage=prices.filter((p)=>p.cost_type==='usage');
        const unpricedScriptTool=stageId==='script_creative_development'&&tool.activities?.includes('script')&&!prices.length;
        const subscriptionOptions=subs.map((price)=>{
          const allocationUnavailable=price.allocation_method==='manual'&&Number(price.rate)>0;
          return `<option value="${safe(price.id)}" ${allocationUnavailable?'disabled':''}>${safe(price.name)} · ${safe(price.rate)} ${safe(price.currency)} / month${allocationUnavailable?' · no automatic project allocation':''}</option>`;
        }).join('');
        return `<article class="tf-tool-card" ${stageId==='editing_finishing'?'style="display:none"':''} data-tool-provider="${safe(tool.provider_id)}"><label class="tf-tool-check"><input type="checkbox" data-tool="${safe(tool.id)}" ${unpricedScriptTool?'disabled':''}><span><strong>${safe(tool.name)}</strong><small>${safe(tool.provider)} · ${safe(tool.activities.join(', '))}</small></span></label>${unpricedScriptTool?'<p class="tf-help">No effective price is recorded. Choose a priced writing model above to calculate this script.</p>':''}<div class="tf-tool-fields" data-tool-fields="${safe(tool.id)}" hidden><p class="tf-help">An existing subscription is allocated as a project cost; it is only cash spending if you choose to purchase it for this project.</p><label>Subscription allocation<select data-sub="${safe(tool.id)}"><option value="">No subscription selected</option>${subscriptionOptions}</select></label>${usage.length?`<label>Usage price<select data-usage="${safe(tool.id)}"><option value="">No usage price selected</option>${usage.map((p)=>`<option value="${safe(p.id)}">${safe(p.name)} · ${safe(p.rate)} ${safe(p.currency)} / ${safe(p.unit)}</option>`).join('')}</select><label>Usage quantity<input type="number" data-quantity="${safe(tool.id)}" min="0" step="0.01" placeholder="Enter quantity"></label>`:''}<label class="tf-boolean"><input type="checkbox" data-purchase="${safe(tool.id)}"><span>Buy subscription for this project</span></label></div></article>`;
      }).join('');
      if(stageId==='editing_finishing'){
        target.querySelectorAll('[data-editing-select]').forEach((radio)=>{
          radio.addEventListener('change',()=>{
            const option=editingOptions[Number(radio.dataset.editingSelect)];
            if(!option?.price)return;
            const tool=option.tool,price=option.price;
            const checkbox=target.querySelector(`[data-tool="${tool.id}"]`);
            if(!checkbox)return;
            checkbox.checked=true;
            checkbox.dispatchEvent(new Event('change'));
            const card=checkbox.closest('.tf-tool-card');
            const sub=card?.querySelector(`[data-sub="${tool.id}"]`);
            const usage=card?.querySelector(`[data-usage="${tool.id}"]`);
            if(sub)sub.value=price.cost_type==='subscription'?price.id:'';
            if(usage)usage.value=price.cost_type==='usage'?price.id:'';
            setStageMode(stageId,'tool');
            target.querySelectorAll('[data-editing-row-tool]').forEach((row)=>{
              row.classList.toggle('is-selected',row.dataset.editingRowTool===tool.id&&row.dataset.editingRowPrice===price.id);
            });
            const quantityInput=target.querySelector(`[data-editing-quantity="${tool.id}"]`);
            const hiddenQuantity=card?.querySelector(`[data-quantity="${tool.id}"]`);
            if(quantityInput&&hiddenQuantity)hiddenQuantity.value=quantityInput.value||'1';
            invalidateEstimate();
          });
        });
        target.querySelectorAll('[data-editing-quantity]').forEach((input)=>{
          input.addEventListener('input',()=>{
            const tool=editingOptions.find((option)=>option.tool.id===input.dataset.editingQuantity)?.tool;
            if(!tool)return;
            const checkbox=target.querySelector(`[data-tool="${tool.id}"]`);
            const card=checkbox?.closest('.tf-tool-card');
            const hiddenQuantity=card?.querySelector(`[data-quantity="${tool.id}"]`);
            if(hiddenQuantity)hiddenQuantity.value=input.value;
            const quantity=Number(input.value||0);
            const price=editingOptions.find((option)=>option.tool.id===tool.id&&option.price?.cost_type==='usage')?.price;
            const estimate=target.querySelector(`[data-editing-estimate-tool="${tool.id}"]`);
            if(estimate&&price){
              const rate=Number(price.rate||0);
              const amount=price.method==='per_1000_units'?rate*quantity/1000:rate*quantity;
              estimate.textContent=`${amount.toFixed(8)} ${price.currency}`;
            }
            invalidateEstimate();
          });
        });
      }
      target.querySelectorAll('[data-select-stage-model]').forEach((button)=>button.addEventListener('click',async()=>{
        const option=modelOptions[Number(button.dataset.selectStageModel)];
        const route=option.route;
        const preferredSpecialty={
          script_creative_development:'scriptwriting-creative-development',
          image_visual_assets:'image-visual-asset-creation',
          video_generation_animation:'video-generation-animation'
        }[stageId];
        button.disabled=true;
        try{
          if(stageId==='image_visual_assets'){
            const assetBoxes=[...document.querySelectorAll('[data-requirement-list="assets"] .tf-item-catalogue')]
              .filter(assetBox=>{
                const assetId=assetBox.dataset.requirementKey.slice('assets:'.length);
                const item=requirementState.assets.find(asset=>String(asset.id)===assetId);
                return assetBox.querySelector('[data-asset-sourcing]')?.value==='ai_generated'&&item&&!item.exists_already;
              });
            if(!assetBoxes.length)throw new Error('Add a visual asset and set its sourcing method to AI-generated before selecting an image model.');
            const nextSelections={...requirementState.catalogue_selections};
            assetBoxes.forEach(assetBox=>{
              const key=assetBox.dataset.requirementKey;
              const assetId=key.slice('assets:'.length);
              const item=requirementState.assets.find(asset=>String(asset.id)===assetId);
              const quantity=Number(assetBox.querySelector('[data-asset-quantity]').value);
              const variations=Number(assetBox.querySelector('[data-asset-variations]').value);
              if(!Number.isInteger(quantity)||quantity<1||!Number.isInteger(variations)||variations<0||quantity+variations>1000){
                throw new Error(`Enter whole-number output and variation quantities for ${item.name||'the visual asset'} (total 1–1,000).`);
              }
              const requestedConfiguration={};
              [['quality','[data-asset-quality]'],['resolution','[data-asset-resolution]'],
                ['aspect_ratio','[data-asset-aspect-ratio]']].forEach(([key,selector])=>{
                const control=assetBox.querySelector(selector);
                requestedConfiguration[key]=String(option.price.configuration?.[key]??control.value.trim());
                control.value=requestedConfiguration[key];
              });
              if(Object.values(requestedConfiguration).some(value=>!value||value.length>40)){
                throw new Error(`Enter a quality, resolution, and aspect ratio for ${item.name||'the visual asset'}.`);
              }
              const tokenPanel=assetBox.querySelector('[data-image-token-estimates]');
              const formulaKeys=new Set((option.price.formula_spec?.components||[]).map(component=>component.quantity_key));
              const formulaQuantities=Object.fromEntries([...tokenPanel.querySelectorAll('[data-image-token-key]')]
                .filter(input=>formulaKeys.has(input.dataset.imageTokenKey)&&input.value!=='')
                .map(input=>[input.dataset.imageTokenKey,String(Number(input.value)*(quantity+variations))]));
              const assumptions={
                quantity:String(quantity),billable_quantity:String(quantity+variations),
                quantity_source:'user_estimate',sourcing_method:'ai_generated',
                total_variations:String(variations),requested_configuration:requestedConfiguration,
                ...(option.price.method==='formula'?{}:{billing_unit:option.price.unit||'generation'}),
                ...(option.price.method==='formula'?{
                  formula_quantities:formulaQuantities,formula_quantities_source:'user_estimate'
                }:{})
              };
              nextSelections[key]={
                entity_type:'model',entity_id:option.model.id,provider_id:route.provider_id,
                offering_id:route.offering_id,access_route_id:route.id,
                pricing_record_id:option.price.id,configuration:option.price.configuration||{},
                label:`${option.model.provider} · ${option.model.name} ${option.model.version} · ${route.name}`,
                assumptions
              };
            });
            const result=await api(root.dataset.requirementsUrl,{
              ...Object.fromEntries(['characters','scenes','voices','assets','audio'].map(name=>[name,requirementState[name]])),
              confirmed:requirementState.confirmed,catalogue_selections:nextSelections
            });
            requirementState.catalogue_selections=result.catalogue_selections||nextSelections;
            const imageGroup=state.groups.get('image-visual-asset-creation');
            if(imageGroup?.stageId==='image_visual_assets')removeGroup('image-visual-asset-creation');
            setStageMode('image_visual_assets','tool');
            renderRequirements();
            target.querySelectorAll('[data-select-stage-model]').forEach((other)=>{
              const selected=other===button;
              other.closest('tr')?.classList.toggle('is-selected',selected);
              other.textContent=selected?'Selected':'Use for assets';
            });
            invalidateEstimate();
            return;
          }
          const specialtySlug=route.specialties.includes(preferredSpecialty)?preferredSpecialty:route.specialties[0];
          let group=state.groups.get(specialtySlug);
          if(!group){
            createGroup(specialtySlug,`${option.model.provider} ${option.model.name}`,{
              script:stageId==='script_creative_development'
            });
            group=state.groups.get(specialtySlug);
          }
          if(!group)throw new Error('The model selection controls could not be created.');
          group.stageId=stageId;
          const stageSelect=group.element.querySelector('[data-group-stage]');
          if(stageSelect)stageSelect.value=stageId;
          await group.restoreSelection({
            provider_id:route.provider_id,offering_id:route.offering_id,access_route_id:route.id,
            subscription_plan_id:route.subscription_plan?.id||null,video_model_id:option.model.id,
            pricing_record_id:option.price.id,workflow_slug:option.price.workflow||undefined,
            configuration:option.price.configuration||{}
          });
          setStageMode(stageId,'tool');
          target.querySelectorAll('[data-select-stage-model]').forEach((other)=>{
            const selected=other===button;
            other.closest('tr')?.classList.toggle('is-selected',selected);
            other.textContent=selected?'Selected':'Select';
          });
        }catch(error){
          target.insertAdjacentHTML('afterbegin',`<p class="tf-alert">${safe(error.message)}</p>`);
        }finally{
          button.disabled=false;
        }
      }));
      const applyProviderFilter=()=>{const providerId=target.querySelector('[data-tool-provider-filter]')?.value||'';target.querySelectorAll('[data-tool-provider]').forEach(card=>{card.hidden=Boolean(providerId)&&card.dataset.toolProvider!==providerId;});};
      const providerSelect=target.querySelector('[data-tool-provider-filter]');if(providerSelect){providerSelect.value=oldProviderFilter;providerSelect.addEventListener('change',applyProviderFilter);applyProviderFilter();}
      target.querySelectorAll('[data-tool]').forEach((checkbox)=>checkbox.addEventListener('change',()=>{const card=checkbox.closest('.tf-tool-card');const fields=card?.querySelector(`[data-tool-fields="${checkbox.dataset.tool}"]`);if(fields)fields.hidden=!checkbox.checked;if(checkbox.checked)setStageMode(stageId,'tool');invalidateEstimate();}));
      target.querySelectorAll('select,input').forEach((el)=>el.addEventListener('change',invalidateEstimate));
      target.querySelectorAll('input[type="number"]').forEach((el)=>el.addEventListener('input',invalidateEstimate));
    });
  }
  function renderClipAssignments() {
    const target=$('tf-clip-assignments'), groups=selectedGroups().filter((group)=>!group.isScript);
    if(!state.plan||!groups.length){target.hidden=true;target.replaceChildren();return;}
    const old=new Map([...target.querySelectorAll('[data-clip-model]')].map((el)=>[el.dataset.sequence,el.value]));
    target.hidden=false; target.innerHTML='<h2>Assign clips to model versions</h2><p class="tf-help">Each clip is billed using its selected model’s effective pricing. Clips start on the first selected model; change assignments here when you use more than one.</p><div class="tf-clip-model-map">'+state.plan.clips.map((clip)=>{const value=old.get(String(clip.sequence_number));return `<label>Clip ${clip.sequence_number} · ${safe(clip.generated_duration_seconds)} seconds<select data-clip-model data-sequence="${clip.sequence_number}">${groups.map((g,i)=>`<option value="${safe(g.slug)}" ${value===g.slug||(!value&&i===0)?'selected':''}>${safe(g.name)} · ${safe(g.model.version)}</option>`).join('')}</select></label>`;}).join('')+'</div>';
    target.querySelectorAll('[data-clip-model]').forEach((el)=>el.addEventListener('change',invalidateEstimate));
  }

  let operationRows=[];
  getJson('/pricing/api/operations/').then((data)=>{operationRows=data.results||[];const select=$('tf-service-options');select.innerHTML='<option value="">Choose an optional service</option>'+operationRows.map((row)=>`<option value="${safe(row.id)}">${safe(row.label)} · ${safe(row.rate)} ${safe(row.currency)} per ${safe(row.unit)}</option>`).join(''); if(!operationRows.length)select.innerHTML='<option value="">No configured optional services</option>';}).catch(()=>{$('tf-service-options').innerHTML='<option value="">Optional service catalogue unavailable</option>';});
  $('tf-add-service').addEventListener('click',()=>{const id=$('tf-service-options').value,row=operationRows.find((x)=>x.id===id);if(!row){message('Select an available optional service.', 'error');return;}setStageMode('voice_audio_production','tool');state.services.push({id:row.id,operation_key:row.operation_key,label:row.label,quantity:$('tf-service-quantity').value||'1'});renderServices();invalidateEstimate();});
  function renderServices(){ $('tf-selected-services').innerHTML=state.services.map((row,i)=>`<li><span>${safe(row.label)}</span> · <label>Quantity <input type="number" min="0.000001" step="any" value="${safe(row.quantity)}" data-service-quantity="${i}"></label> <button type="button" data-remove-service="${i}" aria-label="Remove ${safe(row.label)}">Remove</button></li>`).join('');$('tf-selected-services').querySelectorAll('[data-service-quantity]').forEach((input)=>input.addEventListener('input',()=>{state.services[Number(input.dataset.serviceQuantity)].quantity=input.value;invalidateEstimate();}));$('tf-selected-services').querySelectorAll('[data-remove-service]').forEach((b)=>b.addEventListener('click',()=>{state.services.splice(Number(b.dataset.removeService),1);renderServices();invalidateEstimate();})); }
  function updateOverheadRates(){ const cat=$('tf-overhead-category').value;const rows=overheadData.filter((row)=>row.category===cat);$('tf-overhead-rate').innerHTML='<option value="">Manual amount</option>'+rows.map((r)=>`<option value="${safe(r.id)}">${safe(r.name)} · ${safe(r.rate)} ${safe(r.currency)} per ${safe(r.unit||r.method)}</option>`).join(''); }
  $('tf-overhead-category').addEventListener('change',updateOverheadRates); updateOverheadRates();
  $('tf-add-overhead').addEventListener('click',()=>{const cat=$('tf-overhead-category').value,pricingId=$('tf-overhead-rate').value,amount=$('tf-overhead-amount').value,name=$('tf-overhead-name').value.trim();if(!pricingId&&amount===''){message('Choose a configured rate or enter a manual project amount.','error');return;} state.overheads.push({category:cat,pricing_id:pricingId||undefined,user_amount:pricingId?undefined:amount,name:name||undefined});renderOverheads();invalidateEstimate();});
  function renderOverheads(){ $('tf-overheads').innerHTML=state.overheads.map((row,i)=>`<li>${safe(row.name||row.category)} · ${row.user_amount!==undefined?`${safe(row.user_amount)} ${safe($('tf-currency').value)} (your estimate)`:'configured rate'} <button type="button" data-remove-overhead="${i}">Remove</button></li>`).join('');$('tf-overheads').querySelectorAll('[data-remove-overhead]').forEach((b)=>b.addEventListener('click',()=>{state.overheads.splice(Number(b.dataset.removeOverhead),1);renderOverheads();invalidateEstimate();})); }

  function buildPayload() {
    if(!hasValidClipPlan())throw new Error('Create or re-plan 1–100 clips from the current script before calculating production costs.');
    const groups=selectedGroups();
    const requiredChoice=(group,field,label)=>{const control=$(`tf-${field}-${group.id}`);if(!control||!control.value)throw new Error(`Select a ${label} for ${group.name} before calculating its price.`);return control.value;};
    const videoGroups=groups.filter((group)=>!group.isScript), scriptGroup=groups.find((group)=>group.isScript);
    const clips=state.plan.clips; const assignments=new Map();
    const selects=$('tf-clip-assignments').querySelectorAll('[data-clip-model]');
    if(videoGroups.length)clips.forEach((clip,i)=>{const slug=selects[i]?.value||videoGroups[0].slug;assignments.set(slug,[...(assignments.get(slug)||[]),clip.sequence_number]);});
    const components=videoGroups.map((group)=>{
      const sequences=assignments.get(group.slug)||[];if(!sequences.length)return null;
      const durations=clips.filter((clip)=>sequences.includes(clip.sequence_number)).map((clip)=>clip.generated_duration_seconds);
      const average=durations.reduce((a,b)=>a+Number(b),0)/durations.length;
      const selectedPlan=$(`tf-plan-${group.id}`)?.value||'';
      const selectedOffering=group.isScript?requiredChoice(group,'offering','offering'):requiredChoice(group,'offering','offering');
      const providerSelect=$(`tf-provider-${group.id}`);
      const requestInput=group.element.querySelector('[data-generation-requests]');
      const generationRequests=requestInput?.dataset.touched==='true'?requestInput.value:durations.length;
      const selectedPrice=group.prices.find((price)=>String(price.id)===String(group.priceId));
      const configuredDuration=Number(group.config?.generation_duration_seconds);
      if(Number.isFinite(configuredDuration)&&configuredDuration>0&&durations.some((duration)=>Number(duration)>configuredDuration)){
        throw new Error(`${group.name} is configured for ${configuredDuration}-second outputs, but the clip plan includes a longer clip. Set the preferred maximum clip duration to ${configuredDuration} seconds or less, then re-plan.`);
      }
      return {stage_id:group.stageId,video_model_id:group.model.id,workflow_slug:group.model.workflow||undefined,specialty_slug:group.slug,provider_id:group.isScript?requiredChoice(group,'provider','provider'):providerSelect?.value,offering_id:selectedOffering,access_route_id:group.route||undefined,subscription_plan_id:selectedPlan||undefined,configuration:readConfig(group),pricing_record_id:group.priceId||undefined,...(selectedPrice?.method==='formula'?{billing_quantities:{...group.billingQuantities}}:{}),clip_sequences:sequences,duration_seconds:String(average),generation_requests:generationRequests,clip_count:durations.length,retry_allowance:0};
    }).filter(Boolean);
    if(scriptGroup?.model){
      if(!scriptGroup.route)throw new Error('Select an access route for the scriptwriting provider before calculating its price.');
      const source='ai_assisted';
      const selectedPrice=scriptGroup.prices.find((price)=>String(price.id)===String(scriptGroup.priceId));
      const common={stage_id:'script_creative_development',scriptwriting_component:true,video_model_id:scriptGroup.model.id,workflow_slug:scriptGroup.model.workflow||undefined,specialty_slug:scriptGroup.slug,provider_id:requiredChoice(scriptGroup,'provider','provider'),offering_id:requiredChoice(scriptGroup,'offering','offering'),access_route_id:scriptGroup.route||undefined,subscription_plan_id:$(`tf-plan-${scriptGroup.id}`)?.value||undefined,configuration:readConfig(scriptGroup),pricing_record_id:scriptGroup.priceId||undefined,retry_allowance:0,duration_seconds:'0',clip_count:1,generation_requests:1};
        const addScriptCost=(section,label,rounds)=>{if(!rounds)return;components.push({...common,script_cost_section:section,script_cost_label:label,script_revision_count:rounds,...(selectedPrice?.method==='formula'?{billing_quantities:{...(scriptGroup.scriptQuantities[section]||{})}}:{})});};
      if(source==='ai_assisted'){
        addScriptCost('historical_initial','Initial script development',1);
        addScriptCost('historical_revisions','Requested script revisions',Number($('tf-revision-rounds').value||0));
      }
      addScriptCost('future_refinement','Additional writing and refinement',Number($('tf-future-refinement-rounds').value||0));
    }
    if($('tf-audio-approach').value==='native'&&videoGroups.length){
      for(const component of components){
        if(component.scriptwriting_component)continue;
        const group=groups.find((candidate)=>candidate.slug===component.specialty_slug);
        const audioCapability=group?.capabilities.find((capability)=>capability.key==='audio_mode');
        if(!audioCapability||group.config.audio_mode!=='native_audio')throw new Error('Native audio must be listed as a supported model setting and selected for every assigned video model. Choose manual, existing, or separate audio instead.');
      }
    }
    components.filter((component)=>!component.scriptwriting_component||component.script_cost_section!=='future_refinement').forEach((c)=>setStageMode(c.stage_id,'tool'));
    const selectedTools=toolsData.flatMap((tool)=>{
      const checkbox=[...document.querySelectorAll('[data-tool]')].find((input)=>
        input.dataset.tool===String(tool.id)&&input.checked);
      if(!checkbox)return [];
      const card=checkbox.closest('.tf-tool-card');
      return [{
        stage_id:checkbox.closest('[data-tool-stage]')?.dataset.toolStage||'editing_finishing',
        tool_id:tool.id,offering_id:tool.offering_id||undefined,provider_id:tool.provider_id,
        specialty_slug:tool.activities.includes('script')&&tool.production_stages?.includes('script_creative_development')
          ?'scriptwriting-creative-development'
          :(tool.specialties||[]).find((slug)=>specialtyBoxes.some((box)=>box.checked&&box.value===slug)),
        activities:tool.activities,
        subscription_pricing_id:card?.querySelector(`[data-sub="${tool.id}"]`)?.value||undefined,
        usage_pricing_id:card?.querySelector(`[data-usage="${tool.id}"]`)?.value||undefined,
        usage_quantity:card?.querySelector(`[data-quantity="${tool.id}"]`)?.value??null,
        included_allowance_remaining:card?.querySelector(`[data-allowance="${tool.id}"]`)?.value||undefined,
        manual_allocation:card?.querySelector(`[data-manual-allocation="${tool.id}"]`)?.value||undefined,
        subscription_purchased_for_project:card?.querySelector(`[data-purchase="${tool.id}"]`)?.checked||false,
        expected_monthly_projects:card?.querySelector(`[data-sub="${tool.id}"] option:checked`)?.textContent.match(/(\d+) projects/)?.[1]
      }];
    });
    if(scriptGroup?.model&&selectedTools.some((tool)=>tool.activities.includes('script')&&tool.stage_id==='script_creative_development'))throw new Error('Choose either the selected writing model or a scriptwriting tool to avoid charging the same work twice.');
    selectedTools.forEach((t)=>setStageMode(t.stage_id,'tool'));
    if(components.some((component)=>component.scriptwriting_component&&component.script_cost_section!=='future_refinement'))setStageMode('script_creative_development','tool');
    else setStageMode('script_creative_development','skip');
    const stages = workflow?.getStages() || [];
    if (!components.length && !selectedTools.length && !state.services.length && !state.overheads.length && !stages.some((stage)=>stage.selection_mode==='manual')) {
      throw new Error('Choose a priced production item, add a project expense, or mark a stage as manual before calculating.');
    }
    const payload={calculator_type:'talking_flyer',production_requirements:{characters:requirementState.characters,scenes:requirementState.scenes,voices:requirementState.voices,assets:requirementState.assets,audio:requirementState.audio,catalogue_selections:requirementState.catalogue_selections,confirmed:requirementState.confirmed},talking_flyer:{schema_version:1,script_preparation_method:'ai_assisted',audio_approach:$('tf-audio-approach').value,preferred_clip_duration_seconds:selectedDurations()[0],reserved_seconds_per_clip:$('tf-reserved').value||'0',script:state.narration.normalized_text,word_count:state.narration.word_count,narration_wpm:state.narration.wpm,narration_duration_seconds:state.narration.duration_seconds,clip_plan:{schema_version:1,clip_count:clips.length,clips:clips.map((clip)=>({sequence:clip.sequence_number,word_count:clip.word_count,text:clip.narration_text,duration_seconds:clip.generated_duration_seconds,reserved_duration_seconds:clip.reserved_duration_seconds,usable_duration_seconds:clip.usable_narration_duration_seconds})),total_planned_generated_duration_seconds:state.plan.plan.total_generated_duration_seconds,total_reserved_duration_seconds:state.plan.plan.total_reserved_duration_seconds,total_usable_duration_seconds:state.plan.plan.total_usable_narration_duration_seconds}},components,operations:state.services.map((row)=>({operation_key:row.operation_key,stage_id:'voice_audio_production',quantity:row.quantity,pricing_record_id:row.id})),tools:selectedTools,overheads:state.overheads,production_stages:workflow?.getStages()||[],contingency:{method:$('tf-contingency-method').value,value:$('tf-contingency-value').value||'0'},selling_price_method:$('tf-selling-price-method').value,...($('tf-selling-price-method').value==='none'?{}:{selling_price_value:$('tf-selling-price-value').value}),output_currency:$('tf-currency').value,production:{desired_final_duration_seconds:$('tf-final-duration').value||state.plan.plan.total_usable_narration_duration_seconds,expected_usable_duration_seconds:state.plan.plan.total_usable_narration_duration_seconds}};
    Object.assign(payload.talking_flyer,{future_refinement_description:$('tf-future-refinement-description').value,revision_rounds:Number($('tf-revision-rounds').value||0),future_refinement_rounds:Number($('tf-future-refinement-rounds').value||0),script_usage_assumptions:scriptGroup?.scriptQuantities||{historical_initial:{},historical_revisions:{},future_refinement:{}}});
    return payload;
  }
  $('tf-calculate-cost').addEventListener('click',async()=>{
    alertBox($('tf-cost-error'));try{if(!hasValidClipPlan())throw new Error('Create a valid clip plan with 1–100 clips before calculating production cost.');state.payload=buildPayload();message('Resolving catalogue prices and calculating…');$('tf-calculate-cost').disabled=true;$('tf-calculate-cost').textContent='Calculating…';const data=await api(root.dataset.estimateUrl,state.payload);state.result=data;renderCost(data);renderReviewSummary();$('tf-save-estimate').disabled=false;message(data.status==='complete'?'Estimate calculated.':'Estimate is incomplete because some catalogue prices or exchange rates are missing.',data.status==='complete'?'success':'warning');}catch(error){alertBox($('tf-cost-error'),error.message);message('Review the highlighted assumptions and try again.','error');}finally{$('tf-calculate-cost').disabled=false;$('tf-calculate-cost').textContent='Calculate final estimate';}});
  function renderCost(data){const c=data.commercial, cur=data.output_currency;const val=(x,exact)=>x==null?'Not available':safe(formatExactAmount(x,exact,cur));const labour=(data.production_stages||[]).reduce((sum,stage)=>sum+Number(stage.labour_cost||0),0);const rows=[['Total economic production cost',c.total_economic_production_cost!=null?val(c.total_economic_production_cost,c.total_economic_production_cost_exact):`Incomplete · known portion ${val(c.known_partial_cost,c.known_partial_cost_exact)}`],['AI/model generation cost',val(c.ai_provider_cost)],['Cash expenditure',val(c.cash_expenditure??c.additional_cash_expenditure)],['Allocated subscription cost',val(c.allocated_subscription_cost)],['Optional service costs',val(c.optional_service_cost)],['Labour',val(labour)],['Overheads',val(c.production_overhead_cost)],['Contingency',val(c.contingency_cost)],['Cost per finished video',val(c.cost_per_finished_video)],['Cost per finished second',c.cost_per_finished_video_second?`${val(c.cost_per_finished_video_second)} / second`:'Not available'],['Selling price',val(c.suggested_selling_price)],['Estimated gross profit/loss',val(c.gross_profit)],['Gross profit margin',c.gross_margin_percentage==null?'Not available':`${safe(c.gross_margin_percentage)}%`],['Markup',c.implied_markup_percentage==null?'Not applicable':`${safe(c.implied_markup_percentage)}%`]];
    const fx=[...(data.model_costs||[]),...(data.operation_costs||[]),...(data.production_tool_costs||[])].flatMap((line)=>line.exchange_rate?[line.exchange_rate]:line.fx||[]);
    const stageDetails=(data.production_stages||[]).map((stage)=>`<details class="production-cost-stage"><summary>${safe(stage.stage_name)} · ${safe(stage.selection_mode)} · ${safe(stage.status)} · ${safe(stage.total_stage_cost==null?'Incomplete':formatExactAmount(stage.total_stage_cost,stage.total_stage_cost_exact,stage.currency))}</summary><p>Cash: ${safe(stage.cash_expenditure)} ${safe(stage.currency)} · Allocated subscription: ${safe(stage.allocated_subscription_cost)} ${safe(stage.currency)} · Labour: ${safe(stage.labour_cost)} ${safe(stage.currency)}</p>${(stage.cost_components||[]).map((line)=>`<p>${safe(line.source_type)}: ${safe(line.name||'Cost item')} · ${safe(line.pricing_method||'pricing unavailable')} · ${safe(line.total_cost??'unpriced')} ${safe(line.currency)}</p>`).join('')}${(stage.additional_expenses||[]).map((expense)=>`<p>${safe(expense.name)}: ${safe(expense.amount)} ${safe(expense.currency)} (${safe(expense.source)})</p>`).join('')}${(stage.pricing_assumptions||[]).map((assumption)=>`<p>${safe(typeof assumption==='string'?assumption:JSON.stringify(assumption))}</p>`).join('')}</details>`).join('');
    $('tf-cost-result').hidden=false;$('tf-cost-result').innerHTML=`<div class="tf-result-banner ${data.status==='complete'?'is-complete':'is-incomplete'}"><strong>${data.status==='complete'?'Estimate ready':'Incomplete estimate'}</strong><span>${data.status==='complete'?'All required prices are available.':'Missing prices or exchange rates are not treated as zero.'}</span></div><div class="tf-cost-grid">${rows.map(([a,b])=>`<div><span>${safe(a)}</span><strong>${b}</strong></div>`).join('')}</div><h3>Cost breakdown</h3>${[['Model/API usage',data.model_costs],['Subscriptions and additional usage',data.production_tool_costs],['Optional production services',data.operation_costs],['Project overheads',data.production_overheads]].map(([name,lines])=>`<section class="tf-breakdown"><h4>${safe(name)}</h4>${(lines||[]).length?(lines||[]).map((line)=>`<p><b>${safe(line.model?.name||line.name||line.label||line.operation||line.category||'Selected cost')}</b> · ${safe(line.known_cost??line.base_output_cost??line.allocation??'Incomplete')} ${safe(cur)} · ${safe(line.status||'priced')}${line.verification_status?` · ${safe(line.verification_status)}`:''}</p>`).join(''):'<p>None selected.</p>'}</section>`).join('')}<h3>Production stages</h3>${stageDetails}<h3>Currency and exchange-rate assumptions</h3><p>${fx.length?fx.map((rate)=>`1 ${safe(rate.base_currency)} = ${safe(rate.rate)} ${safe(rate.quote_currency)} (${safe(rate.verification_status||'unverified')})`).join('<br>'):'No conversion was required or an exchange rate is unavailable.'}</p>${data.missing_information?.length?`<div class="tf-alert"><b>Missing information</b><ul>${data.missing_information.map((x)=>`<li>${safe(x)}</li>`).join('')}</ul></div>`:''}${data.warnings?.length?`<p class="tf-note">${data.warnings.map(safe).join('<br>')}</p>`:''}`; $('tf-review-summary').innerHTML=`<p>${safe(state.narration.word_count)} words · ${safe(state.narration.duration_display)} narration · ${safe(state.plan.plan.clip_count)} planned clips · ${safe(state.plan.plan.total_generated_duration_seconds)} generated seconds · ${safe(data.status)} estimate.</p><p>Specialties: ${safe(specialtyBoxes.filter((x)=>x.checked).map((x)=>x.nextElementSibling.textContent.trim()).join(', ')||'None selected')}.</p><p>Selected tools: ${safe(toolsData.filter((tool)=>document.querySelector(`[data-tool="${tool.id}"]`)?.checked).map((tool)=>tool.name).join(', ')||'None')}.</p><p>${safe(selectedGroups().map((g)=>`${g.name} ${g.model.version}`).join(', '))}</p><p>${val(c.total_estimated_production_cost,c.total_estimated_production_cost_exact)} estimated production cost · ${val(c.additional_cash_expenditure)} cash expenditure.</p>`;}
  $('tf-recalculate').addEventListener('click',()=>{invalidateEstimate();step(5);});
  $('tf-save-estimate').addEventListener('click',async()=>{try{if(!state.payload||!state.result)throw new Error('Calculate the estimate before saving.');$('tf-save-estimate').disabled=true;message('Preparing your estimate for project saving…');const data=await api(root.dataset.saveUrl,state.payload);window.location.assign(data.next_url);}catch(e){message(e.message,'error');$('tf-save-estimate').disabled=false;}});

  if(starting?.talking_flyer){
    const source=starting.talking_flyer, stages=starting.production_stages||starting.resolved_snapshot?.production_stages||[];
    $('tf-future-refinement-description').value=source.future_refinement_description||'';$('tf-revision-rounds').value=source.revision_rounds??0;$('tf-future-refinement-rounds').value=source.future_refinement_rounds??0;$('tf-script').value=source.script||'';$('tf-word-count').textContent=`${countWords($('tf-script').value).toLocaleString()} words`;
    const savedScriptGroup=state.groups.get('scriptwriting-creative-development');if(savedScriptGroup&&source.script_usage_assumptions)savedScriptGroup.scriptQuantities=source.script_usage_assumptions;
    $('tf-audio-approach').value=source.audio_approach||'native';
    $('tf-wpm').value=[120,135,150,165,180].includes(Number(source.narration_wpm))?String(source.narration_wpm):'custom';
    if($('tf-wpm').value==='custom')$('tf-custom-wpm').value=source.narration_wpm;
    $('tf-wpm').dispatchEvent(new Event('change'));
    $('tf-reserved').value=source.reserved_seconds_per_clip||source.clip_plan?.clips?.[0]?.reserved_duration_seconds||'0';
    const preferred=Number(source.preferred_clip_duration_seconds||source.clip_plan?.clips?.[0]?.duration_seconds||10);
    if([5,8,10,15,20,30].includes(preferred))$('tf-max-clip-duration').value=String(preferred);else{$('tf-max-clip-duration').value='custom';$('tf-custom-duration').value=String(preferred);$('tf-custom-duration-wrap').hidden=false;}
    const rawInputs=starting.resolved_snapshot||starting;
    const savedScriptComponent=(starting.components||[]).find((component)=>component.scriptwriting_component);
    if(savedScriptComponent&&savedScriptGroup)savedScriptGroup.restoreSelection(savedScriptComponent).catch((error)=>status(savedScriptGroup,`Saved script service unavailable: ${error.message}`));
    if(Array.isArray(rawInputs.production_stages))workflow?.loadStages(rawInputs.production_stages);
    if(rawInputs.selling_price_method){$('tf-selling-price-method').value=rawInputs.selling_price_method;$('tf-selling-price-value').value=rawInputs.selling_price_value||'';$('tf-selling-price-method').dispatchEvent(new Event('change'));}
    $('tf-contingency-method').value=rawInputs.contingency?.method||'none';$('tf-contingency-value').value=rawInputs.contingency?.value||'0';$('tf-contingency-method').dispatchEvent(new Event('change'));
    $('tf-time-script').click();message('Saved script, narration, stage and cost assumptions restored. Confirm current provider prices and re-plan clips before calculating a new estimate.','success');
  }
})();
