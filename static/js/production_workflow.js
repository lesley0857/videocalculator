(() => {
  const definitions = [
    ['script_creative_development', 'Script & Creative Development'],
    ['image_visual_assets', 'Image & Visual Assets'],
    ['voice_audio_production', 'Voice & Audio Production'],
    ['video_generation_animation', 'Video Generation & Animation'],
    ['editing_finishing', 'Editing & Finishing'],
    ['project_cost_assumptions', 'Project Cost Assumptions'],
  ];
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const modes = [['tool','Use a tool or provider'],['manual','Do it manually'],['skip','Skip this stage']];
  const instances = new Map();

  function create(root) {
    if (!root) return null;
    const stages = new Map();
    root.replaceChildren();
    definitions.forEach(([id, name]) => {
      const card = document.createElement('article');
      card.className = 'production-stage';
      card.dataset.stageId = id;
      card.innerHTML = `<header><h3>${esc(name)}</h3><label>Stage choice<select data-mode>${modes.map(([value,label]) => `<option value="${value}" ${value === 'skip' ? 'selected' : ''}>${esc(label)}</option>`).join('')}</select></label></header>
        <p class="production-stage-help" data-description>A skipped stage adds no cost. Any separately listed expense remains part of the estimate.</p>
        <div class="production-stage-fields"><label>Labour method<select data-labour-method><option value="none">No labour cost</option><option value="hours_rate">Hours × hourly rate</option><option value="fixed">Fixed labour amount</option></select></label>
          <label data-hours-wrap hidden>Estimated hours<input type="number" min="0" step="0.01" value="0" data-hours></label>
          <label data-rate-wrap hidden>Hourly rate<input type="number" min="0" step="0.01" value="0" data-rate></label>
          <label data-amount-wrap hidden>Fixed labour amount<input type="number" min="0" step="0.01" value="0" data-amount></label></div>
        <div class="production-stage-expenses"><strong>Additional stage expenses</strong><div data-expenses></div><button type="button" class="button button-secondary" data-add-expense>Add expense</button></div>`;
      root.appendChild(card);
      stages.set(id, card);
      card.querySelector('[data-mode]').addEventListener('change', () => update(card));
      card.querySelector('[data-labour-method]').addEventListener('change', () => update(card));
      card.querySelector('[data-add-expense]').addEventListener('click', () => addExpense(card));
      update(card);
    });
    const instance = {
      getStages() {
        return definitions.map(([stage_id]) => {
          const card = stages.get(stage_id), method = card?.querySelector('[data-labour-method]')?.value || 'none';
          const labour = {method};
          if (method === 'hours_rate') {
            labour.hours = card.querySelector('[data-hours]')?.value || '0';
            labour.rate = card.querySelector('[data-rate]')?.value || '0';
          } else if (method === 'fixed') labour.amount = card.querySelector('[data-amount]')?.value || '0';
          const expenses = [...card.querySelectorAll('[data-expense-row]')].map((row) => ({
            id: row.dataset.expenseId, name: row.querySelector('[data-expense-name]')?.value.trim() || '',
            amount: row.querySelector('[data-expense-amount]')?.value || '0',
            provider: row.querySelector('[data-expense-provider]')?.value.trim() || '',
            product: row.querySelector('[data-expense-product]')?.value.trim() || '',
            service_description: row.querySelector('[data-expense-description]')?.value.trim() || '',
            access_route: row.querySelector('[data-expense-route]')?.value.trim() || '',
            quantity: row.querySelector('[data-expense-quantity]')?.value || '1',
            billing_unit: row.querySelector('[data-expense-unit]')?.value.trim() || '',
            pricing_assumption: row.querySelector('[data-expense-assumption]')?.value.trim() || '',
            notes: row.querySelector('[data-expense-notes]')?.value.trim() || '',
          })).filter((item) => item.name);
          return {stage_id, selection_mode: card?.querySelector('[data-mode]')?.value || 'skip', labour, expenses};
        });
      },
      setMode(stageId, mode = 'tool') {
        const card = stages.get(stageId);
        if (card && modes.some(([value]) => value === mode)) {
          card.querySelector('[data-mode]').value = mode;
          update(card);
        }
      },
      loadStages(rows = []) {
        if (!Array.isArray(rows)) return;
        rows.forEach((row) => {
          const card = stages.get(row.stage_id);
          if (!card) return;
          card.querySelector('[data-mode]').value = row.selection_mode || 'skip';
          const labour = row.labour || {};
          card.querySelector('[data-labour-method]').value = labour.method || 'none';
          card.querySelector('[data-hours]').value = labour.hours || '0';
          card.querySelector('[data-rate]').value = labour.rate || '0';
          card.querySelector('[data-amount]').value = labour.amount || '0';
          card.querySelector('[data-expenses]').replaceChildren();
          (row.expenses || []).forEach((expense) => {
            const expenseRow = document.createElement('div'); expenseRow.className = 'production-stage-expense';
            expenseRow.dataset.expenseRow = ''; expenseRow.dataset.expenseId = expense.id || `expense_${crypto.randomUUID()}`;
            expenseRow.innerHTML = `<label>Tool or expense name<input maxlength="160" data-expense-name value="${esc(expense.name)}"></label><label>Total project cost<input type="number" min="0" step="0.01" value="${esc(expense.amount)}" data-expense-amount></label><details><summary>Provider and pricing details (optional)</summary><label>Provider<input maxlength="160" data-expense-provider value="${esc(expense.provider || '')}"></label><label>Product or model<input maxlength="160" data-expense-product value="${esc(expense.product || '')}"></label><label>Service description<input maxlength="500" data-expense-description value="${esc(expense.service_description || '')}"></label><label>Access route<input maxlength="160" data-expense-route value="${esc(expense.access_route || '')}"></label><label>Quantity<input type="number" min="0.000001" step="any" value="${esc(expense.quantity || '1')}" data-expense-quantity></label><label>Billing unit<input maxlength="40" data-expense-unit value="${esc(expense.billing_unit || '')}"></label><label>Pricing assumption<input maxlength="500" data-expense-assumption value="${esc(expense.pricing_assumption || '')}"></label><label>Notes<input maxlength="1000" data-expense-notes value="${esc(expense.notes || '')}"></label></details><button type="button" class="button button-secondary">Remove</button>`;
            expenseRow.querySelector('button').addEventListener('click', () => expenseRow.remove());
            card.querySelector('[data-expenses]').appendChild(expenseRow);
          });
          update(card);
        });
      },
      stageOptions() { return definitions.map(([value,label]) => ({value,label})); },
    };
    instances.set(root, instance);
    return instance;
  }

  function update(card) {
    const method = card.querySelector('[data-labour-method]').value;
    card.querySelector('[data-hours-wrap]').hidden = method !== 'hours_rate';
    card.querySelector('[data-rate-wrap]').hidden = method !== 'hours_rate';
    card.querySelector('[data-amount-wrap]').hidden = method !== 'fixed';
    const mode = card.querySelector('[data-mode]').value;
    if (mode === 'skip') {
      card.querySelector('[data-labour-method]').value = 'none';
      card.querySelector('[data-hours]').value = '0'; card.querySelector('[data-rate]').value = '0'; card.querySelector('[data-amount]').value = '0';
      card.querySelector('[data-hours-wrap]').hidden = true; card.querySelector('[data-rate-wrap]').hidden = true; card.querySelector('[data-amount-wrap]').hidden = true;
    }
    card.querySelector('[data-description]').textContent = mode === 'skip'
      ? 'Skipped stage: no labour or provider cost is added. Explicit stage expenses remain included.'
      : mode === 'manual' ? 'Manual production: no catalogue provider or tool charge is applied.'
      : 'Catalogue costs are resolved by the server from selected models, tools and services.';
  }

  function addExpense(card) {
    const row = document.createElement('div');
    row.className = 'production-stage-expense'; row.dataset.expenseRow = '';
    row.dataset.expenseId = `expense_${crypto.randomUUID()}`;
    row.innerHTML = '<label>Tool or expense name<input maxlength="160" data-expense-name placeholder="e.g. External editor"></label><label>Total project cost<input type="number" min="0" step="0.01" value="0" data-expense-amount></label><details><summary>Provider and pricing details (optional)</summary><label>Provider<input maxlength="160" data-expense-provider></label><label>Product or model<input maxlength="160" data-expense-product></label><label>Service description<input maxlength="500" data-expense-description></label><label>Access route<input maxlength="160" data-expense-route></label><label>Quantity<input type="number" min="0.000001" step="any" value="1" data-expense-quantity></label><label>Billing unit<input maxlength="40" data-expense-unit></label><label>Pricing assumption<input maxlength="500" data-expense-assumption></label><label>Notes<input maxlength="1000" data-expense-notes></label></details><button type="button" class="button button-secondary">Remove</button>';
    row.querySelector('button').addEventListener('click', () => row.remove());
    card.querySelector('[data-expenses]').appendChild(row);
    row.querySelector('[data-expense-name]').focus();
  }

  window.ProductionWorkflow = {
    initialize() { document.querySelectorAll('[data-production-workflow]').forEach((root) => create(root)); },
    instance() { return instances.values().next().value || null; },
    stageOptions() { return definitions.map(([value,label]) => ({value,label})); },
    setMode(stageId, mode) { for (const instance of instances.values()) instance.setMode(stageId, mode); },
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', window.ProductionWorkflow.initialize);
  else window.ProductionWorkflow.initialize();
})();
