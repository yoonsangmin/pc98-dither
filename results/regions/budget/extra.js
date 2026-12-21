function extraPatterns(select){
 const sets=[
 ["Pixel Studio","ps-bayer2 ps-bayer4 ps-bayer8 ps-hatch-negative ps-hatch-positive ps-hatch-horizontal ps-hatch-vertical ps-crosshatch ps-dots ps-stipple ps-floyd-steinberg ps-custom","Bayer 2|Bayer 4|Bayer 8|사선 ↗|사선 ↘|수평선|수직선|교차선|군집점|불규칙 점묘|Floyd–Steinberg|사용자 타일 예시 3×3"],
 ["ImageMagick","h4x4a h6x6a h4x4o h6x6o c5x5b c6x6w o3x3","경사 망점 4|경사 망점 6|직교 망점 4|직교 망점 6|군집점 5|군집점 6|순서 행렬 3"],
 ["짧은 선","broken broken-r","끊긴 사선 ↗|끊긴 사선 ↘"]]
 for(const [name,ids,labels] of sets){
  let g=document.createElement('optgroup');g.label=name
  ids.split(' ').forEach((id,i)=>g.append(new Option(labels.split('|')[i],id)))
  select.append(g)
 }
}
