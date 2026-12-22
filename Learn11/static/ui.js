// Фильтры открываются поверх каталога. Значения отправляются в Django обычным GET-запросом.
const form = document.getElementById('searchForm');
const filters = document.getElementById('filters');
if (form) {
  document.querySelector('[data-open]').onclick = () => filters.showModal();
  document.querySelector('[data-close]').onclick = () => { form.reset(); filters.close(); };
  filters.addEventListener('cancel', () => form.reset());
  filters.onclick = e => {
    const rect = filters.getBoundingClientRect();
    if (e.target === filters && (e.clientX < rect.left || e.clientX > rect.right ||
      e.clientY < rect.top || e.clientY > rect.bottom)) { form.reset(); filters.close(); }
  };
  form.addEventListener('invalid', e => {
    if (filters.contains(e.target) && !filters.open) filters.showModal();
  }, true);
  form.addEventListener('formdata', e => {
    for (const [k,v] of [...e.formData]) if (!v) e.formData.delete(k);
  });
}
// Закрываем меню при щелчке за его пределами и по клавише Escape.
const menu = document.querySelector('.profile');
if (menu) {
  document.addEventListener('click', e => { if (!menu.contains(e.target)) menu.open = false; });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') menu.open = false; });
}
