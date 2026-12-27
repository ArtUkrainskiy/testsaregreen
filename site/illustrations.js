{
const $=id=>document.getElementById(id);
// a flame standing on (x,y), s = scale
const flame=(x,y,s)=>`<g transform="translate(${x} ${y}) scale(${s})"><g class="fl" style="animation-duration:${(.8+x%7/8).toFixed(2)}s"><path fill="#ff5a1f" d="M0 0C-46 0-62-32-52-66-46-86-32-92-32-118-16-108-10-94-10-82 4-104 6-140-8-180 36-154 56-108 52-78 60-84 62-94 62-104 80-64 72 0 0 0Z"/><path fill="#ffc93d" d="M2 0C-26 0-34-20-28-40-24-54-14-58-12-76-2-68 2-60 2-52 10-64 12-82 6-100 30-80 42-56 38-34 34-12 22 0 2 0Z"/></g></g>`;
const person=(x,y,s,shirt,skin,hair)=>`<g transform="translate(${x} ${y}) scale(${s})"><path fill="${shirt}" d="M-46 120V48C-46 18-26 6 0 6S46 18 46 48V120Z"/><path fill="#0002" d="M18 8C38 14 46 28 46 48V120H22Z"/><rect x="-11" y="-12" width="22" height="28" rx="9" fill="${skin}"/><circle cy="-34" r="32" fill="${skin}"/><path fill="${hair}" d="M-34-34C-38-74 38-78 34-32 24-40 18-52 14-54 0-44-20-44-34-34Z"/><circle cx="-10" cy="-30" r="3.5" fill="#24112f"/><circle cx="12" cy="-30" r="3.5" fill="#24112f"/></g>`;
const R=(x,y,w,h,f,r=0)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${f}"/>`;

// Boston terrier looking at the viewer. The same drawing is used in the interview exercise.
const dog = (mirrored=false) => `<g stroke="#21142b" stroke-width="5" stroke-linejoin="round" stroke-linecap="round">
  <!-- short tail, far legs and tuxedo -->
  <path fill="#241932" d="M281 222Q310 229 318 205C326 194 334 227 304 243L286 246Z"/>
  <path fill="#30223e" d="M214 199H272L257 264L224 299L218 319H185L190 289L209 252Z"/>
  <path fill="#d0bfc8" d="M191 294L225 296L217 322H166Q161 303 183 302Z"/>
  <path fill="#30223e" d="M80 214H125L95 308L61 306Z"/>
  <path fill="#ddcdd1" d="M66 271L100 279L94 322H35Q30 301 56 299Z"/>
  <path fill="#22192f" d="M71 153Q103 126 164 167C194 187 248 172 278 192C304 209 311 231 303 272L312 312L275 316L255 278Q244 266 242 251C209 259 179 276 137 275C93 278 54 258 56 213Z"/>
  <path fill="#443351" stroke="none" d="M236 191C277 178 312 222 298 262Q294 213 246 210Z"/>
  <path fill="#fff9e9" d="M58 163C31 213 50 257 96 274L111 287L127 211L106 171Z"/>
  <path fill="#fff9e9" d="M266 295L305 283L317 318Q317 325 310 325H257Q247 305 270 304Z"/>
  <path fill="#fff9e9" d="M108 241L147 251L144 319Q143 326 136 326H84Q78 305 101 304Z"/>
  <path d="M98 325q-2-9 5-13m165 13q-2-9 5-13" fill="none" stroke-width="3.5"/>
  <!-- bunker coat -->
  <path fill="#f34228" d="M96 161L150 151C181 183 237 158 273 182Q251 210 265 251C222 238 190 273 140 271L82 242Z"/>
  <path fill="#b81d2c" stroke="none" d="M152 217Q201 241 259 232L262 247C222 237 177 274 142 268Z"/>
  <path fill="#ffce33" stroke="none" d="M219 178L244 179Q228 205 237 245L214 250Q202 209 219 178Z"/>
  <path fill="#fffae8" stroke="none" d="M227 178L235 179Q219 207 228 247L220 248Q210 207 227 178Z"/>
  <path fill="#ff4828" d="M96 196Q119 167 150 197C173 220 159 274 159 274L92 265Q88 228 96 196Z"/>
  <path fill="#ffd137" stroke="none" d="M94 232L160 241L158 262L94 253Z"/>
  <path fill="#fff9e9" stroke="none" d="M94 239L160 248L159 255L94 246Z"/>
  <path fill="#ffc533" d="M58 155L148 133L168 168Q125 200 72 189Z"/>
  <circle cx="81" cy="195" r="17" fill="#43e19b"/>
  <path fill="none" d="${mirrored ? 'M89 195l-6 6-10-12' : 'M73 195l6 6 10-12'}" stroke-width="4.5"/>
  <!-- Curious tilt, independent of the shoulders -->
  <g transform="rotate(-14 99 153)">
    <!-- Upright ears behind the helmet -->
    <path fill="#201932" d="M27 95C9 76 5 12 12 6Q21 0 65 64L133 64Q179 -1 186 6C195 17 187 78 171 95Z"/>
    <path fill="#fa9083" stroke="none" d="M29 73Q19 51 20 23Q42 44 50 62ZM169 73Q179 51 178 23Q156 44 148 62Z"/>
    <!-- Black mask and white blaze -->
    <path fill="#201932" d="M24 108Q24 44 99 44Q174 44 174 108C179 155 148 176 99 176C50 176 19 155 24 108Z"/>
    <path fill="#fff9ed" stroke="none" d="M82 58Q94 87 89 109Q86 118 68 126L130 126Q112 118 109 109Q104 87 116 58Z"/>
    <!-- Wide eyes, with the catchlights on the same side -->
    <g stroke="none">
      <circle cx="63" cy="108" r="21" fill="#fff9ed"/>
      <circle cx="135" cy="108" r="21" fill="#fff9ed"/>
      <circle cx="65" cy="109" r="16.5" fill="#100e20"/>
      <circle cx="133" cy="109" r="16.5" fill="#100e20"/>
      <g fill="#fff"><circle cx="60" cy="102" r="6"/><circle cx="128" cy="102" r="6"/></g>
      <g fill="#ffe5b4"><circle cx="71" cy="115" r="2.6"/><circle cx="139" cy="115" r="2.6"/></g>
    </g>
    <path fill="none" d="M46 83Q54 76 66 78M131 80Q142 78 149 85" stroke="#ffefd6" stroke-width="5"/>
    <!-- Short muzzle -->
    <path fill="#fff9ed" stroke="none" d="M99 113C71 113 48 129 54 149Q56 157 68 160Q75 175 99 175Q123 175 130 160Q142 157 144 149C150 129 127 113 99 113Z"/>
    <path fill="#21182c" d="M83 128C83 120 115 120 115 128Q114 135 99 141Q84 135 83 128Z" stroke-width="3"/>
    <path d="M90 127Q93 125 99 126" fill="none" stroke="#8b7e92" stroke-width="3.5"/>
    <path d="M99 140V147M72 151Q85 162 99 147Q113 162 126 151" fill="none" stroke-width="4.5"/>
    <g fill="#65546a" stroke="none">
      <circle cx="68" cy="139" r="2.5"/><circle cx="76" cy="134" r="2.5"/><circle cx="80" cy="143" r="2.5"/>
      <circle cx="130" cy="139" r="2.5"/><circle cx="122" cy="134" r="2.5"/><circle cx="118" cy="143" r="2.5"/>
    </g>
    <!-- Fire helmet with a checked shield -->
    <path fill="#ef3728" d="M31 61Q36 2 99 2Q162 2 167 61Z"/>
    <path fill="#b41a2e" stroke="none" d="M111 6Q155 12 164 56H139Q134 16 111 6Z"/>
    <path fill="none" d="M82 8Q59 19 55 47" stroke="#ff924c" stroke-width="7"/>
    <path fill="#dc2725" d="M18 56Q99 43 180 56C192 58 191 74 178 72Q99 63 20 72C7 74 6 58 18 56Z"/>
    <path fill="none" d="M21 60L60 56" stroke="#ff9650" stroke-width="4"/>
    <path fill="#ffcb32" d="M74 26L99 15L124 26V45Q124 60 99 71Q74 60 74 45Z" stroke-width="4"/>
    <path fill="none" d="${mirrored ? 'M111 42l-9 9-16-19' : 'M87 42l9 9 16-19'}" stroke-width="6"/>
  </g>
</g>`;
$('dog').innerHTML='<circle cx="169" cy="159" r="167" fill="#ff9d76"/><g transform="translate(335 0) scale(-1 1)">'+dog(true)+'</g>';
// Evening skyline and lit windows
let sky = '';
for (let i=1; i<65; i++) {
  const x=(i*541)%1440, y=(i*i*77)%650;
  if (y<80 || (x<730 && y>135 && y<620)) continue;
  sky+='<circle cx="'+x+'" cy="'+y+'" r="'+(1+i%3*.55)+'" fill="#ffddb3" opacity="'+(.2+i%4*.15)+'"/>';
}
for (const [y0,fill,step] of [[650,'#642444',92],[730,'#431c3d',115],[808,'#251430',142]]) {
  for (let x=-32; x<1440; x+=step) {
    const y=y0-Math.abs((x*71)%103)+(x<630 ? (y0===650?125:55) : 0),w=step+1;
    sky+=R(x,y,w,310,fill)+R(x+15,y-13,34,14,fill);
    if(x%5===0 && (x>400 || y>760))sky+=R(x+32,y-44,4,44,fill)+R(x+30,y-46,8,7,'#f56b53',3);
    for(let i=0;i<3;i++)for(let j=0;j<5;j++){
      if((x+i*5+j*3)%7>3)sky+=R(x+15+i*23,y+18+j*28,10,13,'#ffac6650',2);
    }
  }
}
$('sky').innerHTML=sky;
// Fire behind the rooftop, with a few sparks lifted by the hot air.
let h=`<defs>
  <linearGradient id="blaze" x2="0" y2="1"><stop stop-color="#ff5134"/><stop offset=".65" stop-color="#ff6b1d"/><stop offset="1" stop-color="#ffce32"/></linearGradient>
  <linearGradient id="smoke" x2=".6" y2="1"><stop stop-color="#442044" stop-opacity="0"/><stop offset="1" stop-color="#9c3851"/></linearGradient>
</defs>
<path fill="url(#smoke)" d="M171 332C53 283 122 153 197 155C157 36 287 12 322 53C318-34 466-81 485-13C546-52 678-30 620 82C731 104 695 236 589 230C658 335 544 396 469 362Z"/>
<path class="moon" fill="#fff1c4" d="M51 46a39 39 0 1 0 33 54A40 40 0 0 1 51 46Z"/>
<path fill="url(#blaze)" d="M88 428Q45 387 97 346C111 265 156 182 211 182L299 206L422 224Q505 222 517 353Q543 342 550 325Q561 350 553 426Z"/>
`;
function fire(x,y,scale,flip=1) {
  return `<g transform="translate(${x} ${y}) scale(${scale*flip} ${scale})">
    <g class="fl" style="animation-duration:${1.9+scale}s">
      <path fill="url(#blaze)" d="M-42 0C-114-31-99-115-80-155Q-83-124-52-105C-70-173 20-203-32-314C69-262 29-177 58-134Q76-152 73-197C127-136 113-38 53 0Z"/>
      <path fill="#ffbd22" d="M-25 0Q-92-36-65-106Q-62-82-45-75C-57-130 7-141 3-210C57-163 14-108 50-82Q66-100 67-121Q93-39 20 0Z"/>
      <path fill="#ffe773" d="M-11 0Q-43-24-23-84L-13-62Q7-85 4-119Q67-42 26 0Z"/>
    </g>
  </g>`;
}
h+=fire(382,428,1.09,-1)+fire(475,428,.83)+fire(524,428,.52,-1)+fire(160,428,.76,-1)+fire(99,428,.45)+fire(248,428,.63);
for(const [x,y,r] of [[100,168,7],[459,72,8],[536,186,10],[562,153,4],[512,105,3],[122,201,3],[65,246,6],[581,255,6],[577,352,4],[390,57,5],[354,127,3],[96,225,4],[177,125,4],[423,131,4],[73,323,4],[507,216,4]]){
  h+=`<path transform="translate(${x} ${y}) scale(${r}) rotate(${x%73-30})" fill="${r%2?'#ffde65':'#ff772b'}" d="M0 1Q-1.4.3.5-1.8Q1.5 1 0 1"/>`;
}
h+='<g transform="translate(150 99)">'+dog()+'</g>';
// Roof and checkmark windows
const floors = 10;
h+=R(91,435,463,96*(floors+1),'#ffebc8')+R(472,435,82,96*(floors+1),'#d69876')+R(91,437,463,18,'#8d3d4a55');
h+=R(68,422,510,23,'#24142e',6)+R(68,419,510,10,'#542443',5);
h+=R(183,465,198,60,'#261633',11)+'<text x="282" y="510" text-anchor="middle" font-family="Lilita One,Arial Black,sans-serif" font-size="44" fill="#ffcd42">#TAG</text>';
for(let row=0;row<floors;row++)for(let col=0;col<4;col++){
  const x=117+col*86,y=544+row*96;
  if(!col) h+=R(490,y,45,77,'#126349',6)+R(490,y,45,68,'#21ac78',6);
  h+=R(x,y,70,77,'#106448',7)+R(x,y,70,68,'#3ddc91',7)+`<path d="m${x+18} ${y+34} 13 13 23-27" fill="none" stroke="#103d37" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>`;
}
$('scene').innerHTML=h;
// load: three steps, their heights in proportion
$('s4').innerHTML=flame(440,150,.75)+flame(500,150,.6)+[[10,65,'#f7c64f'],[20,130,'#ff9d3d'],[40,260,'#d92b1c']].map(([n,t,f],i)=>R(20+i*180,400-t,160,t,f)+`<text x="${100+i*180}" y="388" text-anchor="middle" font-family="Lilita One,Arial Black,sans-serif" font-size="46" fill="${i>1?'#fff1dc':'#24112f'}">${n}</text>`+Array.from({length:1<<i},(_,k)=>person(100+i*180+(k-((1<<i)-1)/2)*38,400-t-50.4,.42,['#35184a','#fff1dc','#2f7f99','#c23a5e'][(k+i)%4],['#d89a6f','#8d5a3c','#f2b98f','#5f3a28'][(k+i)%4],['#24112f','#6b2c1a','#d9a03f','#24112f'][(k+i)%4])).join('')).join('')+'<text x="20" y="36" font-family="Lilita One,Arial Black,sans-serif" font-size="26" fill="#24112f">Requests a second</text>';
// build: a crane lowers the database onto the unfinished office
$('s0').innerHTML=R(0,372,560,28,'#1d0f2b')+[0,1,2].map(i=>R(250,360-i*76,270,12,'#fff1dc')+(i<2?[250,331,422,508].map(x=>R(x,296-i*76,12,64,'#e9c9ae')).join(''):'')).join('')+R(262,296,69,64,'#3ddc84')+'<path d="m282 328 11 12 20-25" fill="none" stroke="#0b3d27" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'+R(92,50,16,322,'#ffc93d')+R(70,360,60,12,'#ffc93d')+R(24,44,440,14,'#ffc93d')+R(24,58,50,36,'#59306f',4)+R(84,58,32,36,'#ff6a2b',4)+'<path d="M100 14 34 46M100 14 330 46M100 14V50" stroke="#ffc93d" stroke-width="5"/><path d="M386 58V92M346 122 386 92 426 122" fill="none" stroke="#fff1dc" stroke-width="4"/><path fill="#57c4b8" d="M340 124V182C340 200 432 200 432 182V124Z"/><path fill="#3c9d93" d="M404 124H432V182C432 190 420 194 404 196Z"/><ellipse cx="386" cy="124" rx="46" ry="13" fill="#8fe0d6"/><path d="M340 154C340 172 432 172 432 154" fill="none" stroke="#2a1538" stroke-width="4"/>'+person(176,312,.5,'#ff6a2b','#8d5a3c','#ffc93d');
// floor 3: a calm developer, a green screen, a burning server
$('server').innerHTML='<g fill="#d9714c"><circle cx="450" cy="30" r="34"/><circle cx="500" cy="12" r="44"/><circle cx="410" cy="8" r="30"/></g>'+flame(435,140,.5)+flame(490,140,.65)+R(400,134,130,270,'#3a1d4d',8)+[0,1,2,3].map(i=>R(414,150+i*46,102,34,'#59306f',4)+`<circle cx="430" cy="${167+i*46}" r="6" fill="#ff5a1f"/>`).join('')+person(130,222,1.25,'#35184a','#f2b98f','#6b2c1a')+R(284,320,20,30,'#24112f')+R(214,212,160,112,'#24112f',8)+R(224,222,140,92,'#3ddc84',3)+'<path d="m268 268 20 22 36-44" fill="none" stroke="#0b3d27" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/>'+R(0,348,560,52,'#7a3024')+R(0,348,560,12,'#a34a35')+R(28,306,36,42,'#fff1dc',5)+'<path d="M28 316h-9a10 10 0 0 0 0 20h9" fill="none" stroke="#fff1dc" stroke-width="7"/>';
// floor 2: the counter and the crowd
let cr='';const sk=['#f2b98f','#8d5a3c','#d89a6f','#5f3a28'],sh=['#35184a','#ff6a2b','#fff1dc','#ffc93d','#c23a5e'],ha=['#24112f','#6b2c1a','#d9a03f','#3a1d4d'];
for(let r=0;r<3;r++)for(let c=0;c<8+(r%2);c++)cr+=person(35+c*70-(r%2)*35,250+r*52,.62,sh[(c*2+r)%5],sk[(c+r*3)%4],ha[(c*3+r)%4]);
$('crowd').innerHTML=R(150,24,260,134,'#24112f',14)+'<path fill="#ff5a6e" d="M212 122c-42-28-32-60-13-60 7 0 12 5 13 10 1-5 6-10 13-10 19 0 29 32-13 60Z"/><text x="322" y="124" text-anchor="middle" font-family="Lilita One,Arial Black,sans-serif" font-size="92" fill="#fff1dc">17</text>'+cr;
// floor 1: a frozen phone and a queue
$('frozen').innerHTML='<g transform="translate(0 14)">'+R(60,40,190,346,'#24112f',26)+R(74,62,162,296,'#cfeef5',10)+'<path d="M155 185a42 42 0 1 1-42 42" fill="none" stroke="#2f7f99" stroke-width="13" stroke-linecap="round"/><path fill="#fff" d="M52 54c0-18 14-26 34-26h140c22 0 32 8 32 28l-10 44-10-34-12 58-14-58-12 30-14-32-14 52-14-50-16 28-12-30-12 46-14-48-14 30Z"/></g>'+person(320,282,1.1,'#c23a5e','#8d5a3c','#24112f')+person(410,286,1.05,'#35184a','#f2b98f','#d9a03f')+person(500,282,1.1,'#2f7f99','#d89a6f','#6b2c1a');
}
