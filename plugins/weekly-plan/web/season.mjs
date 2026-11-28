// Northern Hemisphere meteorological seasons, based on the computer's local date.
export function seasonForMonth(month) {
  if (month >= 2 && month <= 4) return 'spring';
  if (month >= 5 && month <= 7) return 'summer';
  if (month >= 8 && month <= 10) return 'autumn';
  return 'winter';
}
export function applySeason(date = new Date()) {
  const season = seasonForMonth(date.getMonth());
  if (document.body.dataset.season === season) return;
  document.body.dataset.season = season;
  const names = {spring:'春日嫩绿',summer:'夏日薄荷',autumn:'秋日杏金',winter:'冬日雾蓝'};
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content',
    {spring:'#f1f6e9',summer:'#edf6f1',autumn:'#faf3e6',winter:'#eef3f8'}[season]);
  document.querySelector('.brand')?.setAttribute('title',names[season]+' · 随本机日期自动切换背景');
}
