# Generates the matched PCM recordings from Flite's built-in English voice.
$ErrorActionPreference = 'Stop'
$audioDir = $PSScriptRoot
$clean = Join-Path $audioDir 'handoff-clean.wav'
$dropout = Join-Path $audioDir 'handoff-dropout.wav'
$filters = "[0:a]aresample=16000,adelay=5000[intro];[1:a]aresample=16000,adelay=10000[warning];[intro][warning]amix=inputs=2:normalize=0,apad=whole_dur=13[agent];[agent][2:a]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR"
ffmpeg -nostdin -v error -y -f lavfi -i 'flite=text=Which code did you receive:voice=slt' -f lavfi -i 'flite=text=Please never share your one time password:voice=slt' -f lavfi -i 'anullsrc=r=16000:cl=mono' -filter_complex $filters -t 13 -c:a pcm_s16le $clean
if ($LASTEXITCODE) { throw 'Clean recording generation failed' }
ffmpeg -nostdin -v error -y -i $clean -af "volume=0:enable='between(t,10.48,10.89)':eval=frame" -c:a pcm_s16le $dropout
if ($LASTEXITCODE) { throw 'Dropout recording generation failed' }
