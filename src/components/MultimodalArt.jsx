import { useId } from "react";

const teal = "#315B52";
const sage = "#85AA98";
const terra = "#A35430";
const cap = "M51 77C50 43 75 20 111 18C149 15 181 39 185 76C189 101 179 118 161 130L150 119L150 98Q140 78 124 88L108 104L99 80Q77 65 51 77Z";
const electrodes = [[83,36],[113,26],[145,35],[165,53],[65,57],[94,51],[125,49],[149,64],
  [177,77],[83,74],[111,72],[139,79],[165,94],[109,94],[173,111],[155,113]];
const signals = Array.from({length:5}, (_, i) => Array.from({length:181}, (_, j) => {
  const x = 234 + j * .79;
  const y = 51 + i * 19 + 1.8 * Math.sin(j * .18 + i * .7) + 1.2 * Math.sin(j * .7 + i * 1.8)
    + .7 * Math.sin(j * 1.43 + i) + 3.1 * Math.exp(-Math.pow((j - 92 - i * 9) / 15, 2)) * Math.sin(j * .42);
  return `${j ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`;
}).join(" "));

export function EEGArt({ checking }) {
  const id = useId();
  const paint = name => `url(#${id}-${name})`;
  return <svg className="eeg-portrait amfn-portrait" data-validating={checking} viewBox="0 0 420 190"
    role="img" aria-label="Illustration of external scalp EEG electrodes and synthetic electrical activity traces">
    <defs>
      <linearGradient id={`${id}-skin`} x2=".9" y2="1"><stop stopColor="#FCFDF8"/><stop offset="1" stopColor="#DCE7D9"/></linearGradient>
      <linearGradient id={`${id}-cap`} x2="1" y2="1"><stop stopColor="#E4EDE1"/><stop offset="1" stopColor="#BDD1BF"/></linearGradient>
      <linearGradient id={`${id}-film`} x2="1" y2="1"><stop stopColor="#3E5147"/><stop offset="1" stopColor="#263B30"/></linearGradient>
      <clipPath id={`${id}-cap-clip`}><path d={cap}/></clipPath>
      <clipPath id={`${id}-screen`}><rect x="222" y="38" width="164" height="104" rx="6"/></clipPath>
    </defs>
    <path d="M24 20H396M24 166H396" stroke="#9DB4A2" strokeWidth=".6" opacity=".5"/>
    <ellipse cx="120" cy="164" rx="73" ry="6" fill={teal} opacity=".06"/>
    <ellipse cx="119" cy="89" rx="84" ry="71" stroke="#B5C8B7" strokeWidth=".6" strokeDasharray="2 5" fill="none"/>
    <path d="M89 161L95 144C82 145 69 143 66 133L66 121L59 115L62 108L51 104Q46 102 50 96L57 80C48 54 65 30 90 22C126 8 162 24 178 50C194 76 188 111 170 129Q157 140 160 151L171 161Z"
      fill={paint("skin")} stroke="#8DA994" strokeWidth="1.05" strokeLinejoin="round"/>
    <path d="M61 91Q68 86 76 90M66 123L74 124M95 144Q116 140 128 131" stroke="#9EB6A2" strokeWidth=".8" strokeLinecap="round" fill="none"/>
    <path d="M139 103C150 94 159 101 155 112Q151 125 142 119Q134 115 139 103Z" fill="#E0E9DD" stroke="#8DA994" strokeWidth=".9"/>
    <path d="M144 107Q152 101 152 110L145 116" stroke="#9EB6A2" strokeWidth=".8" fill="none"/>
    <path d={cap} fill={paint("cap")} stroke="#729985" strokeWidth="1.1"/>
    <g clipPath={paint("cap-clip")}>
      <path d="M75 20Q65 49 99 80M105 14Q94 49 108 104M135 16Q122 55 124 88M161 28Q148 62 150 98M180 46Q168 88 161 130M43 45Q111 15 176 45M43 65Q116 32 187 66M54 83Q117 53 189 88M104 105Q147 78 184 110"
        stroke="#729985" strokeWidth=".65" opacity=".67" fill="none"/>
      {electrodes.map(([x,y]) => <path key={`${x}-${y}`} d={`M${x} ${y} Q${x+24} ${y+5} 166 120`} stroke="#F7FAF3" strokeWidth=".8" opacity=".85" fill="none"/>)}
      {electrodes.map(([x,y],i) => {
        const color = i % 5 === 0 ? terra : "#729985";
        return <g key={`${x}-${y}`}>
          <ellipse cx={x} cy={y+1.3} rx="4.7" ry="4.2" fill={teal} opacity=".12"/>
          <ellipse cx={x} cy={y} rx="4.7" ry="4.2" fill="#F7FAF3" stroke={color} strokeWidth=".85"/>
          <circle className="eeg-portrait-sensor" style={{"--sensor-delay":`${i * .1}s`}} cx={x} cy={y} r="1.7" fill={color} stroke="#729985" strokeWidth=".3"/>
        </g>;
      })}
    </g>
    <path d="M83 36L51 25H27M162 94C188 94 191 88 210 88" stroke={sage} strokeWidth=".9" fill="none"/>
    <circle cx="83" cy="36" r="2" fill={terra}/>
    <circle cx="209" cy="88" r="2" fill="#729985"/>
    <text x="119" y="176" fill="#59665F" fontSize="8" letterSpacing="1.2" textAnchor="middle">SCALP ELECTRODES</text>
    <rect x="218" y="34" width="178" height="126" rx="11" fill={teal} opacity=".1" transform="translate(2 3)"/>
    <rect x="215" y="31" width="178" height="126" rx="11" fill="#F9FBF6" stroke="#9DB5A0"/>
    <rect x="222" y="38" width="164" height="104" rx="6" fill={paint("film")}/>
    <g clipPath={paint("screen")}>
      <g stroke="#C8D9C6" strokeWidth=".4" opacity=".12">
        {Array.from({length:12}, (_, i)=><path key={i} d={`M${226+i*14} 39V142`}/>)}
        {Array.from({length:6}, (_, i)=><path key={i} d={`M223 ${47+i*17}H386`}/>)}
      </g>
      {signals.map((d,i)=><g key={d}>
        <circle cx="228" cy={51+i*19} r="1.2" fill="#C9DCC8"/>
        <path d={d} stroke={i===2 ? "#D9AD93" : "#C8DCC7"} strokeWidth=".85" strokeLinejoin="round" fill="none" opacity=".9"/>
      </g>)}
      <rect className="eeg-portrait-sweep" x="232" y="39" width="22" height="102" fill="#D7E9D4" fillOpacity=".13" opacity="0"/>
    </g>
    <text x="304" y="151" fill={teal} fontSize="7.8" letterSpacing="1.2" textAnchor="middle">ELECTRICAL ACTIVITY</text>
    <text x="304" y="176" fill="#69746E" fontSize="7.5" letterSpacing="1" textAnchor="middle">EEG · ILLUSTRATION</text>
  </svg>;
}

const sagittalFolds = [[-31,-14,-22,-5],[-21,-29,-14,-23],[-7,-33,-4,-27],[10,-29,8,-22],
  [25,-19,19,-10],[31,-4,24,1],[-37,3,-28,4],[-28,16,-21,10]];

function SidePanel({ x, label, film, children }) {
  return <g transform={`translate(${x} 39)`}>
    <rect x="3" y="4" width="109" height="112" rx="9" fill={teal} opacity=".07"/>
    <rect width="109" height="112" rx="9" fill="#F7F9F4" stroke="#A5BCAA" strokeWidth=".9"/>
    <rect x="6" y="6" width="97" height="88" rx="5" fill={film}/>
    {children}
    <text x="54.5" y="105" textAnchor="middle" fontSize="8" letterSpacing="1" fill="#59665F">{label}</text>
  </g>;
}

export function MRIArt({ checking }) {
  const id = useId();
  const film = `url(#${id}-film)`;
  const tissue = `url(#${id}-tissue)`;
  return <svg className="mri-portrait amfn-portrait" data-validating={checking} viewBox="0 0 420 190"
    role="img" aria-label="Conceptual illustrations of sagittal, axial and coronal MRI perspectives">
    <defs>
      <linearGradient id={`${id}-film`} x2="1" y2="1"><stop stopColor="#3E5147"/><stop offset="1" stopColor="#24362E"/></linearGradient>
      <radialGradient id={`${id}-tissue`}><stop stopColor="#DEE4D8"/><stop offset=".7" stopColor="#BECBBE"/><stop offset="1" stopColor="#91A598"/></radialGradient>
      <clipPath id={`${id}-axial`}><rect x="7" y="7" width="124" height="123" rx="7"/></clipPath>
    </defs>
    <path d="M26 20H394M26 170H394" stroke="#9DB4A2" strokeWidth=".6" opacity=".5"/>
    <ellipse cx="210" cy="161" rx="158" ry="9" fill={teal} opacity=".06"/>
    <SidePanel x={19} label="SAGITTAL" film={film}>
      <g transform="translate(54 49) scale(.82)">
        <path d="M-42 12C-55-2-46-28-25-37C-8-46 13-42 30-29C43-18 48 0 38 16C30 25 17 27 13 37L4 43L-4 30C-21 33-36 27-42 12Z" fill="#8E9E90"/>
        <path d="M-36 9C-45-7-35-28-18-34C2-43 25-30 33-15C41 0 31 17 18 19L4 24C-4 13-18 15-23 22C-31 19-36 16-36 9Z" fill={tissue} stroke="#ADBCAF" strokeWidth="1.2"/>
        <path d="M-26-18C-14-27 1-28 13-16C21-7 18 5 8 10C-4 16-14 7-18 13" stroke="#607968" strokeWidth="3.5" strokeLinecap="round" fill="none"/>
        <path d="M-15-12C-2-22 12-13 10-3C8 6-3 3-8 6" stroke="#E0E7DA" strokeWidth="4" strokeLinecap="round" fill="none"/>
        <path d="M3 16Q13 14 17 24L11 35L5 40L-2 26Z" fill="#BCC9BA" stroke="#647E6D"/>
        <path d="M21 19C39 10 44 26 31 34L18 32L13 25Z" fill="#AABCAE" stroke="#6E8777"/>
        {sagittalFolds.map(([x,y,endX,endY])=><path key={`${x}-${y}`} d={`M${x} ${y} Q${endX+4} ${endY-4} ${endX} ${endY}`}
          fill="none" stroke="#6A8273" strokeWidth="2" strokeLinecap="round"/>)}
        {Array.from({length:4},(_,i)=><path key={i} d={`M${19+i*3} ${21+i*2}q8 0 10 -4`} stroke="#607968" fill="none"/>)}
      </g>
    </SidePanel>
    <SidePanel x={288} label="CORONAL" film={film}>
      <g transform="translate(54.5 49) scale(.83)">
        <path d="M0-38C-24-47-43-26-45-7C-51 15-34 30-19 30L-10 39H10L19 30C34 30 51 15 45-7C43-26 24-47 0-38Z" fill="#93A798"/>
        <path d="M-3-33C-25-40-39-21-39-3C-44 13-30 25-17 25L-8 32H-3ZM3-33C25-40 39-21 39-3C44 13 30 25 17 25L8 32H3Z" fill={tissue}/>
        {[-1,1].map(s=><g key={s} transform={`scale(${s} 1)`}>
          <path d="M7-26Q20-33 27-21Q34-18 32-8Q40 0 30 9Q34 19 20 19L11 24" stroke="#718A7B" strokeWidth="2.4" strokeLinecap="round" fill="none"/>
          <path d="M10-9Q20-15 23-5Q23 2 13 3L7 10L5 0Z" fill="#40594A"/>
          <path d="M8 13Q18 9 25 14L18 22L10 21Z" fill="#A2B6A5" stroke="#718A7B"/>
          <path d="M12-29L15-20M29-23L25-15M38-5L30-2M32 15L24 10" stroke="#6D8776" strokeWidth="2" strokeLinecap="round"/>
        </g>)}
        <path d="M0-37V27" stroke="#4C6656" strokeWidth="1.7"/>
        <path d="M-7 29H7L5 40H-5Z" fill="#C4D0C1"/>
      </g>
    </SidePanel>
    <g transform="translate(141 18)">
      <rect x="4" y="5" width="138" height="149" rx="12" fill={teal} opacity=".12"/>
      <rect width="138" height="149" rx="12" fill="#FCFDF8" stroke="#8FAA96"/>
      <rect x="7" y="7" width="124" height="123" rx="7" fill={film}/>
      <g transform="translate(69 68)">
        <path d="M0-53C-33-57-55-30-54 0C-58 30-33 53 0 53C33 53 58 30 54 0C55-30 33-57 0-53Z" fill="none" stroke="#93A798" strokeWidth="1.7" opacity=".8"/>
        <path d="M0-47C-26-54-49-28-48-1C-52 27-25 49 0 45C25 49 52 27 48-1C49-28 26-54 0-47Z" fill="#8FA394" stroke="#D1DBCD" strokeWidth="1.2"/>
        {[-1,1].map(s=><g key={s} transform={`scale(${s} 1)`}>
          <path d="M3-43C14-47 32-37 39-23C48-12 47 6 41 18C36 35 20 43 3 41L4 22C10 15 8 9 4 4L5-10Z" fill={tissue}/>
          <path d="M8-38C20-40 28-32 29-23C42-20 43-9 33-1C45 8 32 19 29 20C35 29 20 36 8 33" stroke="#6C8675" strokeWidth="3" strokeLinecap="round" fill="none"/>
          <path d="M14-29Q26-28 25-15Q34-12 26-5Q21 1 26 11Q20 23 10 24" stroke="#9CAE9D" strokeWidth="4.5" strokeLinecap="round" fill="none"/>
          <path d="M7-14C16-22 22-15 16-8L7-3L9 5C20 9 21 16 13 19L5 11L4 0Z" fill="#3D5848"/>
          <path d="M25-40Q25-32 20-31M38-29Q30-26 33-20M45-13Q34-11 37-5M44 4Q33 7 36 14M34 30Q27 23 20 28M17 40Q17 32 11 35" stroke="#708978" strokeWidth="2.8" strokeLinecap="round" fill="none"/>
          <path d="M8-45L10-34M12 40L8 30" stroke="#748C7A" strokeWidth="2.1" strokeLinecap="round" fill="none"/>
        </g>)}
        <path d="M0-46Q-2-25 0-8Q2 16 0 44" stroke="#496353" strokeWidth="1.6" fill="none"/>
        <ellipse rx="52" ry="51" fill="none" stroke="#D9E6D6" strokeWidth=".7" opacity=".5"/>
      </g>
      <path d="M14 22V14H22M116 14H124V22M14 115V123H22M116 123H124V115" stroke="#D8E5D6" strokeWidth=".8" opacity=".5" fill="none"/>
      <g clipPath={`url(#${id}-axial)`}>
        <g className="mri-portrait-sweep" opacity="0">
          <rect x="8" y="20" width="122" height="15" fill="#C0D9C2" opacity=".17"/>
          <path d="M8 27H130" stroke="#DAEED8" strokeWidth="1.1" strokeDasharray="4 3"/>
        </g>
      </g>
      <text x="69" y="142" textAnchor="middle" fontSize="8" letterSpacing="1.5" fill={teal}>AXIAL · T1</text>
    </g>
    <path d="M128 95H141M279 95H288" stroke={sage} strokeWidth=".8" strokeDasharray="2 3"/>
    <text x="210" y="182" textAnchor="middle" fontSize="7.5" letterSpacing="1.5" fill="#69746E">STRUCTURAL IMAGING · ILLUSTRATION</text>
  </svg>;
}

export function CognitiveArt({ kind }) {
  return <svg viewBox="0 0 82 62" aria-hidden="true">
    {kind === "task" ? <g transform="rotate(-9 40 31)">
      <rect x="11" y="11" width="58" height="41" rx="8" fill="#D8E5DA"/>
      <rect x="9" y="7" width="58" height="41" rx="8" fill="#F9FAF5" stroke={sage}/>
      {Array.from({ length: 12 }, (_, i) => <rect key={i} x={16 + i%4*11} y={13 + Math.floor(i/4)*10} width="7" height="7" rx="2"
        fill={i === 6 ? teal : i === 9 ? terra : i%3 === 0 ? sage : "#DDE9DF"}/>)}
      <path d="M45 39h11l5-4" fill="none" stroke={teal} strokeWidth="1"/>
    </g> : <g transform="rotate(-8 40 31)" fill="none" stroke={sage}>
      <rect x="20" y="10" width="36" height="42" rx="5" transform="rotate(12 38 31)" fill="#D8E5DA"/>
      <path d="M24 7h21l11 11v31a4 4 0 0 1-4 4H24a4 4 0 0 1-4-4V11a4 4 0 0 1 4-4Z" fill="#F9FAF5"/>
      <path d="M45 7v10h10M27 25h20M27 31h15M27 37h12"/>
      {kind === "history" ? <g stroke={teal}><circle cx="53" cy="44" r="9" fill="#E8EFE9"/><path d="M53 39v5h4"/></g>
        : <path d="m41 43 3 3 5-6" stroke={terra} strokeWidth="1.4"/>}
    </g>}
  </svg>;
}
