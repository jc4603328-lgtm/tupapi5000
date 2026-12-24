const $ = id => document.getElementById(id);
let token = '', role = '', pending = null;
const names = {tasks:'Tareas', users:'Usuarios', products:'Productos', orders:'Ventas', ideas:'Ideas'};
const fields = {
  tasks: [['title','Título','text']],
  users: [['username','Usuario','text'],['password','Contraseña (12 caracteres o más)','password'],['role','Rol (user o admin)','text']],
  products: [['name','Nombre','text'],['price_cents','Precio en céntimos','number'],['stock','Existencias','number']],
  orders: [['product_id','ID del producto','number'],['quantity','Cantidad','number']],
  ideas: [['text','Idea','text'],['category','Categoría','text']]
};
function message(text) { $('message').textContent = text; }
async function api(method, path, body) {
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, {method, headers, body: body === undefined ? undefined : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Error de solicitud');
  return result;
}
async function showList(kind) {
  try { $('results').textContent = JSON.stringify(await api('GET','/' + kind), null, 2); message(''); }
  catch (e) { message(e.message); }
}
function selectModule(kind) {
  const editor = $('editor');
  editor.replaceChildren();
  const title = document.createElement('h3');
  title.textContent = names[kind];
  editor.append(title);
  if ((kind === 'users' || kind === 'products') && role !== 'admin') {
    showList(kind); return;
  }
  const form = document.createElement('form');
  for (const [key, label, type] of fields[kind]) {
    const wrapper = document.createElement('label');
    wrapper.textContent = label;
    const input = document.createElement('input');
    input.name = key; input.type = type; input.required = true;
    if (type === 'number') { input.min = key === 'price_cents' || key === 'stock' ? '0' : '1'; input.step = '1'; }
    if (type === 'password') input.minLength = 12;
    if (key === 'role') input.value = 'user';
    if (key === 'category') input.value = 'general';
    wrapper.append(input); form.append(wrapper);
  }
  const submit = document.createElement('button');
  submit.textContent = 'Crear ' + ({tasks:'tarea',users:'usuario',products:'producto',orders:'venta',ideas:'idea'})[kind];
  form.append(submit);
  form.onsubmit = async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    for (const [key,,type] of fields[kind]) if (type === 'number') data[key] = Number(data[key]);
    const body = kind === 'orders' ? {items:[data]} : data;
    try {
      const result = await api('POST','/' + kind,body);
      $('results').textContent = JSON.stringify(result,null,2);
      form.reset(); message('Guardado.');
    } catch (e) { message(e.message); }
  };
  editor.append(form);
  if (kind !== 'orders') {
    const edit = document.createElement('form');
    const heading = document.createElement('h4'); heading.textContent = 'Editar por ID'; edit.append(heading);
    const idLabel = document.createElement('label'); idLabel.textContent = 'ID';
    const idInput = document.createElement('input'); idInput.type = 'number'; idInput.min = '1'; idInput.required = true;
    idLabel.append(idInput); edit.append(idLabel);
    for (const [key,label,type] of fields[kind]) {
      const wrap = document.createElement('label'); wrap.textContent = label + ' (opcional)';
      const input = document.createElement('input'); input.name = key; input.type = type;
      if (type === 'number') { input.min = '0'; input.step = '1'; }
      if (type === 'password') input.minLength = 12;
      wrap.append(input); edit.append(wrap);
    }
    if (kind === 'users' || kind === 'products') {
      const wrap = document.createElement('label'); wrap.textContent = 'Estado';
      const select = document.createElement('select'); select.name = 'active';
      for (const [value,label] of [['','Sin cambios'],['true','Activo'],['false','Inactivo']]) {
        const option = document.createElement('option'); option.value = value; option.textContent = label; select.append(option);
      }
      wrap.append(select); edit.append(wrap);
    }
    const save = document.createElement('button'); save.textContent = 'Guardar cambios'; edit.append(save);
    edit.onsubmit = async event => {
      event.preventDefault();
      const raw = Object.fromEntries(new FormData(edit)), data = {};
      for (const [key,,type] of fields[kind]) if (raw[key] !== '') data[key] = type === 'number' ? Number(raw[key]) : raw[key];
      if (raw.active) data.active = raw.active === 'true';
      try {
        $('results').textContent = JSON.stringify(await api('PATCH','/' + kind + '/' + Number(idInput.value),data),null,2);
        edit.reset(); message('Actualizado.');
      } catch (e) { message(e.message); }
    };
    editor.append(edit);
    if (kind === 'tasks' || kind === 'ideas') {
      const remove = document.createElement('button'); remove.textContent = 'Eliminar por ID';
      remove.onclick = async () => {
        if (!idInput.reportValidity() || !window.confirm('¿Eliminar este registro?')) return;
        try { await api('DELETE','/' + kind + '/' + Number(idInput.value)); edit.reset(); await showList(kind); message('Eliminado.'); }
        catch (e) { message(e.message); }
      };
      edit.append(remove);
    }
  }
  if (kind === 'tasks') {
    const complete = document.createElement('form');
    const label = document.createElement('label'); label.textContent = 'ID de tarea para marcar como hecha';
    const input = document.createElement('input'); input.type = 'number'; input.min = '1'; input.required = true;
    label.append(input);
    const button = document.createElement('button'); button.textContent = 'Marcar hecha';
    complete.append(label,button);
    complete.onsubmit = async event => {
      event.preventDefault();
      try { $('results').textContent = JSON.stringify(await api('PATCH','/tasks/' + Number(input.value),{done:true}),null,2); message('Tarea actualizada.'); }
      catch (e) { message(e.message); }
    };
    editor.append(complete);
  }
  if (kind === 'orders' && role === 'admin') {
    const cancel = document.createElement('form');
    const label = document.createElement('label'); label.textContent = 'ID de venta para cancelar';
    const input = document.createElement('input'); input.type = 'number'; input.min = '1'; input.required = true;
    label.append(input);
    const button = document.createElement('button'); button.textContent = 'Cancelar venta';
    cancel.append(label,button);
    cancel.onsubmit = async event => {
      event.preventDefault();
      if (!window.confirm('¿Cancelar esta venta y devolver las unidades al inventario?')) return;
      try { $('results').textContent = JSON.stringify(await api('POST','/orders/' + Number(input.value) + '/cancel'),null,2); message('Venta cancelada.'); }
      catch (e) { message(e.message); }
    };
    editor.append(cancel);
  }
  showList(kind);
}
$('login').onsubmit = async event => {
  event.preventDefault();
  try {
    const result = await api('POST','/login',Object.fromEntries(new FormData(event.target)));
    token = result.token; role = result.user.role;
    $('identity').textContent = result.user.username + ' · ' + role;
    $('login').reset(); $('login').hidden = true; $('panel').hidden = false;
    $('modules').replaceChildren();
    for (const kind of Object.keys(names)) {
      if (kind === 'users' && role !== 'admin') continue;
      const button = document.createElement('button'); button.textContent = names[kind];
      button.onclick = () => selectModule(kind); $('modules').append(button);
    }
    message(''); selectModule('tasks');
  } catch (e) { message(e.message); }
};
$('logout').onclick = async () => {
  try { await api('POST','/logout'); } catch (e) { message(e.message); }
  token = ''; role = ''; pending = null; $('panel').hidden = true; $('login').hidden = false;
  $('proposal').hidden = true; $('results').textContent = '';
};
$('interpret').onsubmit = async event => {
  event.preventDefault(); pending = null; $('proposal').hidden = true;
  try {
    const result = await api('POST','/interpret',Object.fromEntries(new FormData(event.target)));
    if (result.proposal.needs_clarification) { message(result.proposal.needs_clarification); return; }
    pending = result.proposal;
    $('proposalData').textContent = JSON.stringify(pending,null,2);
    $('proposal').hidden = false; message('');
  } catch (e) { message(e.message); }
};
$('discard').onclick = () => { pending = null; $('proposal').hidden = true; message('Propuesta descartada.'); };
$('confirm').onclick = async () => {
  if (!pending) return;
  const action = pending; pending = null; $('proposal').hidden = true;
  try {
    $('results').textContent = JSON.stringify(await api(action.method,action.path,action.body),null,2);
    $('interpret').reset(); message('Acción completada.');
  } catch (e) { message(e.message); }
};
