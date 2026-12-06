import React from 'react';
import {AbsoluteFill, Composition, registerRoot, useCurrentFrame} from 'remotion';

function TestScene() {
  const frame = useCurrentFrame();
  return <AbsoluteFill style={{
    background: '#111716', color: '#ffe3a9', display: 'grid',
    placeContent: 'center', font: '42px Georgia',
  }}>
    <span style={{transform: `translateX(${frame * 4 - 28}px)`}}>Studio animation</span>
  </AbsoluteFill>;
}

registerRoot(() => <Composition id="StudioTest" component={TestScene}
  width={640} height={360} fps={24} durationInFrames={24}/>);
