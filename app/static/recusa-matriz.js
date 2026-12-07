(function(){
  const pesos={baixa:1,media:2,alta:3};
  const rotulos={baixa:'Baixa',media:'Média',alta:'Alta'};
  const riscos={A:{baixa:'medio',media:'alto',alta:'alto'},B:{baixa:'baixo',media:'medio',alta:'alto'},C:{baixa:'baixo',media:'medio',alta:'medio'}};
  function valor(container,nome){return container.querySelector(`[name="${nome}"]:checked`)?.value||'';}
  function atualizar(container){
    container.querySelectorAll('.severity-card').forEach(card=>card.classList.toggle('selected',!!card.querySelector('input:checked')));
    container.querySelectorAll('[data-matriz-cell]').forEach(cell=>cell.classList.remove('active-cell'));
    const severidade=valor(container,'potencial');
    const fatores=['matriz_exposicao','matriz_controles','matriz_ocorrencia'].map(nome=>valor(container,nome));
    const legado=container.querySelector('.matriz-legado');
    legado?.classList.toggle('d-none',!(severidade&&fatores.some(item=>!item)));
    const prob=container.querySelector('.matriz-probabilidade'),risco=container.querySelector('.matriz-risco'),formula=container.querySelector('.matriz-formula');
    if(fatores.some(item=>!item)){prob.textContent='Aguardando';prob.className='badge bg-secondary matriz-probabilidade';risco.textContent='Aguardando';risco.className='badge bg-secondary matriz-risco';formula.textContent='Preencha a matriz.';return;}
    const media=fatores.reduce((s,item)=>s+pesos[item],0)/3;
    const probabilidade=media<=1.5?'baixa':media<=2.3?'media':'alta';
    prob.textContent=rotulos[probabilidade];
    if(!severidade){risco.textContent='Aguardando';formula.textContent='Selecione a severidade.';return;}
    const nivel=riscos[severidade][probabilidade];
    risco.textContent=`RISCO ${nivel.toUpperCase()}`;
    risco.className=`badge matriz-risco ${nivel==='alto'?'bg-danger':nivel==='medio'?'bg-warning text-dark':'bg-success'}`;
    formula.textContent=`Severidade ${severidade} + Probabilidade ${rotulos[probabilidade]}`;
    container.querySelector(`[data-matriz-cell="${severidade}-${probabilidade}"]`)?.classList.add('active-cell');
  }
  window.preencherMatrizRecusa=function(container,dados){
    ['potencial','matriz_exposicao','matriz_controles','matriz_ocorrencia'].forEach(nome=>{
      container.querySelectorAll(`[name="${nome}"]`).forEach(input=>input.checked=input.value===(dados[nome]||''));
    });
    const justificativa=container.querySelector('[name="justificativa_matriz"]');if(justificativa)justificativa.value=dados.justificativa_matriz||'';
    atualizar(container);
  };
  document.addEventListener('DOMContentLoaded',()=>document.querySelectorAll('[data-matriz-recusa]').forEach(container=>{container.addEventListener('change',()=>atualizar(container));atualizar(container);}));
})();
