import React from "react";
import { StyleSheet } from "react-native";
import Svg, {
  Circle,
  Defs,
  Ellipse,
  G,
  LinearGradient as SvgLinearGradient,
  Path,
  Stop,
} from "react-native-svg";

export function WorkspaceLandscapeIllustration() {
  return (
    <Svg
      width="100%"
      height="100%"
      viewBox="0 0 360 190"
      preserveAspectRatio="xMidYMid slice"
      style={StyleSheet.absoluteFill}
    >
      <Defs>
        <SvgLinearGradient id="workspace-sky" x1="0%" y1="0%" x2="0%" y2="100%">
          <Stop offset="0%" stopColor="#174C55" />
          <Stop offset="48%" stopColor="#E3A66F" />
          <Stop offset="100%" stopColor="#F5D6A0" />
        </SvgLinearGradient>
        <SvgLinearGradient id="workspace-lake" x1="0%" y1="0%" x2="0%" y2="100%">
          <Stop offset="0%" stopColor="#9DC5AE" stopOpacity="0.78" />
          <Stop offset="100%" stopColor="#315F4E" stopOpacity="0.12" />
        </SvgLinearGradient>
        <SvgLinearGradient id="workspace-foreground" x1="0%" y1="0%" x2="0%" y2="100%">
          <Stop offset="0%" stopColor="#1B5A3C" />
          <Stop offset="100%" stopColor="#082D20" />
        </SvgLinearGradient>
      </Defs>
      <Path d="M0 0H360V190H0Z" fill="url(#workspace-sky)" />
      <Circle cx="283" cy="57" r="36" fill="#FFE8B6" opacity={0.2} />
      <Circle cx="283" cy="57" r="18" fill="#FFE5A5" />
      <Path
        d="M0 111C30 101 43 72 83 83C108 90 121 75 146 83C176 91 186 72 213 79C247 87 256 100 283 88C311 76 338 81 360 91V190H0Z"
        fill="#7B8D70"
        opacity={0.76}
      />
      <Path
        d="M0 128C38 105 72 120 105 108C139 95 165 119 198 111C226 104 249 92 279 108C307 123 337 112 360 119V190H0Z"
        fill="#4E7652"
      />
      <Path
        d="M0 148C44 129 70 141 105 130C145 117 174 143 212 135C246 128 274 117 309 132C332 142 349 134 360 132V190H0Z"
        fill="#285D41"
      />
      <Path
        d="M128 136C154 130 174 136 195 132C217 128 234 136 252 132C276 127 291 130 311 135C329 140 344 136 360 139V160C338 157 324 155 306 157C281 160 264 153 244 158C222 163 201 155 182 161C163 166 146 158 128 163Z"
        fill="url(#workspace-lake)"
        opacity={0.88}
      />
      <Path
        d="M171 145C204 143 219 146 241 143M205 153C232 151 251 153 271 150M288 144C307 145 324 147 343 145"
        stroke="#F7D8A2"
        strokeWidth={1.2}
        opacity={0.52}
        fill="none"
      />
      <Path
        d="M0 158C35 145 67 156 103 148C134 141 164 156 194 151C230 144 258 154 287 149C314 144 336 151 360 145V190H0Z"
        fill="url(#workspace-foreground)"
      />
      <Path
        d="M0 174C43 164 77 173 116 164C161 153 188 169 224 165C270 160 310 173 360 158V190H0Z"
        fill="#082B1D"
      />
      <G opacity={0.86}>
        <Path d="M33 170L35 126" stroke="#133D2B" strokeWidth={4} strokeLinecap="round" />
        <Path
          d="M35 131C12 127 8 116 14 111C22 107 29 114 35 119C38 105 48 102 54 107C58 113 50 121 39 126C58 119 67 125 64 131C59 139 45 136 35 131Z"
          fill="#103A29"
        />
        <Path d="M322 165L325 133" stroke="#123B2B" strokeWidth={3.5} strokeLinecap="round" />
        <Path
          d="M325 137C307 132 305 125 311 121C318 118 322 124 326 128C330 117 339 116 343 121C346 127 337 133 329 136C344 133 351 138 347 143C341 147 332 143 325 137Z"
          fill="#103A29"
        />
      </G>
      <G opacity={0.44}>
        <Ellipse cx="100" cy="171" rx="37" ry="5" fill="#071F17" />
        <Ellipse cx="254" cy="174" rx="45" ry="6" fill="#071F17" />
      </G>
    </Svg>
  );
}
