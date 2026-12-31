'use strict';
const paths = {
  home:'M3 10 12 3l9 7v11H3z M9 21v-7h6v7',
  proof:'M15 4H4v16h16V10 M8 9l3 3 9-9 M8 16h8',
  talk:'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-5 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M8 9h8 M8 13h5',
  quill:'M3 21L16 8 M5 19l1-7L15 3a4.25 4.25 0 0 1 6 6l-4 4h-5l2 2-3 3z',
  compass:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M16.5 7.5l-3 6-6 3 3-6z M10.5 10.5l3 3',
  book:'M3 4q5-2 9 1 4-3 9-1v15q-5-2-9 1-4-3-9-1z M12 5v15',
  library:'M4 4h4v16H4z M12 4v16 M15 5l4-1 3 15-4 1z',
  people:'M15 20v-2a6 5 0 0 0-12 0v2 M9 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8 M16 4a3.6 3.6 0 0 1 0 7 M18 14q4 1 4 6',
  check:'M8 4H5v17h14V4h-3 M9 2h6v4H9z M8 13l3 3 5-6',
  tree:'M6 3a3 3 0 1 0 .01 0 M18 15a3 3 0 1 0 .01 0 M6 15a3 3 0 1 0 .01 0 M6 9v6 M6 10q0 2 5 2h4q3 0 3 3',
  docs:'M6 3h8l5 5v13H6z M14 3v6h5 M9 13h7 M9 17h5',
  refresh:'M20 9a8.5 8.5 0 1 0 0 6 M20 4v5h-5',
  help:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0 M9 9a3 3 0 1 1 5 2q-2 1-2 3 M12 17h.01',
  export:'M12 3v11 M7 10l5 5 5-5 M4 15v5h16v-5',
  edit:'M5 14L16 3l5 5-11 11-6 1z M14 5l5 5 M14 20h7',
  up:'M4 15v5h16v-5 M12 15V3 M7 8l5-5 5 5',
  clock:'M21.4 12a9.4 9.4 0 1 1-18.8 0 9.4 9.4 0 0 1 18.8 0 M12 7v5l3 2',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0 M16 16l5 5',
  arrow:'M9 6l6 6-6 6',down:'M6 9l6 6 6-6',close:'M6 6l12 12 M18 6L6 18',
  link:'M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2 M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  box:'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M8 5l9 5',
  bolt:'M13 2L4 14h7l-1 8 10-13h-8z',
  flag:'M5 21V4q3-3 7 0t8 0v10q-4 3-8 0t-7 0',
  tick:'M4 12l5 5L20 6',add:'M5 12h14M12 5v14',menu:'M4 6h16M4 12h16M4 18h16',
  lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  open:'M14 4h6v6 M20 4L10 14 M11 5H4v15h15v-7',
  alert:'M12 3l10 17H2z M12 9v4 M12 16h.01',
  layers:'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
  person:'M17 8a5 5 0 1 1-10 0 5 5 0 0 1 10 0 M4 21a8 7 0 0 1 16 0',
  spark:'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9z M19 2v6 M16 5h6',
};
function icon(name,size=18) {
  return `<svg class="icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.book}"/></svg>`;
}
const brand = `<svg aria-hidden="true" width="36" height="36" viewBox="0 0 42 42"><path fill="#f6f1ff" d="M1 6l16 9 8 23z"/><path fill="#a794e5" d="M17 15L36 5 25 38z"/><path fill="#d9cbff" d="M14 19L41 4 27 22 25 38z"/><path fill="#9885d5" d="M14 19l13 3-2 16z"/><path fill="#d9cbff" d="M3 12l11 7 4 10z"/></svg>`;
const crane = `<svg class="cranes" viewBox="0 0 420 180" aria-hidden="true">
<g fill="none" stroke="#c9bbdf"><path stroke-dasharray="4 5" d="M-24 168C110 79 207 142 219 103S109 62 155 144 323 175 441 92"/>
<circle cx="317" cy="81" r="114" opacity=".35"/><circle cx="317" cy="81" r="122" opacity=".35"/></g>
<circle cx="310" cy="77" r="65" fill="#faf8fe" opacity=".67"/>
<g transform="translate(156 4) rotate(-6 120 90)">
<path fill="#b0a0db" d="M39 67L72 40 103 90 84 108 67 57Z"/>
<path fill="#74639c" d="M39 67L72 40 67 57Z"/><path fill="#9580c0" d="M67 57L103 90 84 108Z"/>
<path fill="#c7b7e6" d="M105 102L104 32 154 95 252 56 166 110 119 126Z"/>
<path fill="#9681c2" d="M114 103L104 32 154 95Z"/>
<path fill="#8976b5" d="M84 108L138 72 169 109 120 128Z"/>
<path fill="#d6c8ef" d="M83 108L199 12 140 106 120 128Z"/>
<path fill="#f6f2ff" d="M83 108L199 12 129 91Z"/>
<path fill="#a38fce" d="M83 108L129 91 120 128Z"/>
<path fill="#b6a5d9" d="M120 128L149 93 168 109Z"/>
<path fill="#9986c7" d="M168 109L154 95 252 56Z"/></g>
<g fill="#ad92c6"><path d="M154 30q8 0 8-9 0 9 8 9-8 0-8 9 0-9-8-9M382 123q6 0 6-8 0 8 6 8-6 0-6 8 0-8-6-8"/><circle cx="200" cy="130" r="3"/><circle cx="384" cy="28" r="2"/></g>
<g transform="translate(80 76) scale(.38) rotate(14)" opacity=".65"><path fill="#b3a3d7" d="M0 0l20 20L72-8 43 32 36 59Z"/><path fill="#977bb8" d="M0 0l35 29 1 30z"/><path fill="#e3daf8" d="M0 0l20 20 14 9Z"/></g></svg>`;

// Original portraits belong to the demo only. Other books use monograms.
function portrait(i) {
 const hair=['#353044','#633f3b','#3b4044'][i], skin=['#f7d5bb','#f4cfb1','#ecc29f'][i];
 const bg=['#c6bcdf','#f2d8ba','#bddad7'][i];
 return `<svg viewBox="0 0 100 100" aria-hidden="true">
 <rect width="100" height="100" fill="${bg}"/><circle cx="79" cy="29" r="21" fill="#fff" opacity=".24"/>
 <g fill="${hair}">${i===0?'<circle cx="28" cy="28" r="16"/><path d="M18 44Q18 9 53 13Q87 17 78 56L69 76H24Z"/>':i===1?'<path d="M16 74L22 40Q26 8 59 12Q85 15 81 54L87 81Q70 86 60 80L40 86Z"/>':'<path d="M23 48Q10 14 35 17Q30 5 53 11Q85 8 78 55L69 59L31 59Z"/>'}</g>
 <path fill="${skin}" d="M40 62v15L27 80L50 101 74 79 61 74V59Z"/>
 <path fill="#d39a82" d="M40 62v10q14 8 21-4v-9Z"/>
 <path fill="${['#456768','#934f46','#484758'][i]}" d="M6 100Q8 81 39 74L51 85 62 74Q94 79 96 100Z"/>
 <path fill="#fff9ec" d="M38 70L51 84 63 70 70 77 51 108 31 77Z"/>
 <path fill="${skin}" d="M30 42Q18 36 24 51Q26 58 33 55Q37 72 53 73Q69 72 74 49L72 29Q36 12 30 42"/>
 <path d="M52 46l-1 8 4 1M48 61q5 3 10-1" fill="none" stroke="#a66159" stroke-width="1.4" stroke-linecap="round"/>
 <g fill="${hair}"><ellipse cx="43" cy="48" rx="2" ry="3"/><ellipse cx="63" cy="48" rx="2" ry="3"/></g>
 <g fill="none" stroke="${hair}" stroke-width="2" stroke-linecap="round"><path d="M37 41q5-3 10-1M59 40q5-2 9 1"/></g>
 <path fill="${hair}" d="${['M26 44Q17 14 53 15Q79 16 76 49Q72 29 63 25Q59 29 47 34L54 27Q44 36 35 36L31 52Z','M24 48Q23 11 56 15Q78 15 78 45L70 36 64 24 64 36 47 34 49 24 43 36 34 36 30 60Z','M26 45Q16 19 43 16Q69 5 79 33L72 44 68 26Q43 32 38 29L31 52Z'][i]}"/>
 ${i!==1?'<g fill="none" stroke="#49404d" stroke-width="1.45"><circle cx="42" cy="48" r="8"/><circle cx="64" cy="48" r="8"/><path d="M50 48h6M34 47l-7-3"/></g>':''}
 ${i===0?'<path stroke="#e8bb78" stroke-width="3" stroke-linecap="round" d="M16 21l19 12"/><circle fill="#f3c875" cx="28" cy="56" r="3"/>':i===1?'<path d="M35 70L51 85 69 72 68 86 53 94 35 85Z" fill="#be784a"/>':'<path fill="#44383a" d="M44 59Q52 53 62 59L55 60 51 59Z"/><path fill="#7e7459" d="M46 84h10l-2 6 4 10H44l5-10Z"/>'}</svg>`;
}
