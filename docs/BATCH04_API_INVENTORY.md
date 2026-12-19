# Batch 04 — installed native API inventory

Observed 2026-12-16 ICT: FL Studio Producer Edition 26.2.1 build 5875, MIDI API 45, embedded Python 3.12.1. Controller introspection enumerated 452 callable symbols across 14 modules and 556 integer MIDI constants. This is an installed-build symbol census, not a guarantee of callable signatures, safety or execution.

Sources: [Image-Line MIDI scripting](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm), [Piano Roll scripting](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm), installed factory Piano roll script reference.txt, live meta.introspect and repository AST. Only identifiers and values are published; raw private discovery remains local. Official website was accessible through research browsing; direct workstation HTML fetch returned HTTP 403, so the function-name cross-check below uses the browsed module tables.

The original installed census is retained; the matching corrected controller has since been installed and reloaded, and the static mapping includes the corrected channel event-editor references. Each mapped row shows static controller references (including availability checks and transitive helpers), not a guarantee of a successful call. A dash means no statically mapped handler, not necessarily an unavailable native function. Dynamic dispatch, aliases and references outside handlers require manual review. Unmapped hardware/display, MIDI and helper symbols are not automatically promoted to user-facing tools; other unmapped DAW functions are candidates or conditional pending signature, intent and safe fixture qualification. No blanket raw native dispatcher is added.

| Module | Callable symbols | Statically mapped |
| --- | ---: | ---: |
| arrangement | 12 | 8 |
| channels | 54 | 33 |
| device | 37 | 1 |
| general | 30 | 16 |
| launchMapPages | 12 | 0 |
| midi | 1 | 0 |
| mixer | 76 | 40 |
| patterns | 31 | 15 |
| playlist | 42 | 11 |
| plugins | 13 | 11 |
| screen | 28 | 0 |
| transport | 20 | 12 |
| ui | 72 | 19 |
| utils | 24 | 0 |
| Total | 452 | 166 |

## Controller functions by module

### arrangement

| Native member | Referencing bridge action(s) |
| --- | --- |
| `addAutoTimeMarker` | `playlist.addMarker` |
| `currentTime` | — |
| `currentTimeHint` | — |
| `getMarkerName` | `playlist.listMarkers` |
| `jumpToMarker` | `arrangement.jumpMarker` |
| `liveSelection` | — |
| `liveSelectionStart` | — |
| `selectionClear` | `arrangement.clearSelection`, `arrangement.selectionStatus`, `arrangement.setSelection` |
| `selectionEnd` | `arrangement.clearSelection`, `arrangement.selectionStatus`, `arrangement.setSelection` |
| `selectionIsActive` | `arrangement.clearSelection`, `arrangement.selectionStatus`, `arrangement.setSelection` |
| `selectionSet` | `arrangement.clearSelection`, `arrangement.selectionStatus`, `arrangement.setSelection` |
| `selectionStart` | `arrangement.clearSelection`, `arrangement.selectionStatus`, `arrangement.setSelection` |

### channels

| Native member | Referencing bridge action(s) |
| --- | --- |
| `channelCount` | `channels.all`, `channels.clearStepSequence`, `channels.count`, `channels.fillEachNSteps`, `channels.getGridBit`, `channels.getStepParams`, `channels.getStepSequence`, `channels.quickQuantize`, `channels.rerollLoopStarter`, `channels.routeToMixer`, `channels.setGridBit`, `channels.setStepParam`, `channels.setStepSequence`, `channels.solo`, `mixer.linkChannelToTrack`, `mixer.snapshot`, `plugins.fpcPads`, `project.metadata`, `project.snapshot`, `ui.openPianoRoll` |
| `channelNumber` | — |
| `closeGraphEditor` | — |
| `deselectAll` | — |
| `fillEachNSteps` | `channels.fillEachNSteps` |
| `focusEditor` | — |
| `getActivityLevel` | — |
| `getChannelColor` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `ui.selectedChannel` |
| `getChannelIndex` | `channels.routeToMixer`, `mixer.linkChannelToTrack` |
| `getChannelMidiInPort` | — |
| `getChannelName` | `channels.all`, `channels.info`, `channels.routeToMixer`, `channels.select`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `mixer.snapshot`, `project.snapshot`, `ui.selectedChannel` |
| `getChannelPan` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `ui.selectedChannel` |
| `getChannelPitch` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `ui.selectedChannel` |
| `getChannelType` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `ui.selectedChannel` |
| `getChannelVolume` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `ui.selectedChannel` |
| `getCurrentStepParam` | `channels.getStepParams`, `channels.setStepParam` |
| `getGridBit` | `channels.clearStepSequence`, `channels.fillEachNSteps`, `channels.getGridBit`, `channels.getStepSequence`, `channels.setGridBit`, `channels.setStepSequence` |
| `getGridBitWithLoop` | — |
| `getRecEventId` | `ui.openPianoRoll` |
| `getStepParam` | — |
| `getSwing` | `channels.getSwing`, `channels.setSwing` |
| `getTargetFxTrack` | `channels.all`, `channels.info`, `channels.routeToMixer`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `mixer.linkChannelToTrack`, `mixer.snapshot`, `project.snapshot`, `ui.selectedChannel` |
| `incEventValue` | — |
| `isChannelMuted` | `channels.all`, `channels.info`, `channels.mute`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `mixer.snapshot`, `project.snapshot`, `ui.selectedChannel` |
| `isChannelSelected` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `ui.selectedChannel` |
| `isChannelSolo` | `channels.all`, `channels.info`, `channels.selected`, `channels.setColor`, `channels.setName`, `channels.setPan`, `channels.setPitch`, `channels.setVolume`, `channels.solo`, `ui.selectedChannel` |
| `isGraphEditorVisible` | — |
| `isGridBitAssigned` | — |
| `isHighLighted` | — |
| `midiNoteOn` | `channels.triggerNote` |
| `muteChannel` | `channels.mute`, `channels.solo` |
| `processRECEvent` | — |
| `quickQuantize` | — |
| `rerollLoopStarterLoop` | — |
| `rerollLoopStarterSample` | — |
| `rerollLoopStarterSteps` | — |
| `selectAll` | — |
| `selectChannel` | `channels.select` |
| `selectOneChannel` | `channels.select`, `pianoroll.addArpeggio`, `pianoroll.addChord`, `pianoroll.addNotes`, `pianoroll.clear`, `pianoroll.deleteNotes`, `pianoroll.duplicate`, `pianoroll.humanize`, `pianoroll.quantize`, `pianoroll.read`, `pianoroll.transpose`, `ui.openPianoRoll`, `ui.scrollToChannel` |
| `selectedChannel` | `channels.selected`, `project.metadata`, `project.snapshot`, `ui.openPianoRoll`, `ui.selectedChannel` |
| `setChannelColor` | `channels.setColor` |
| `setChannelName` | `channels.setName` |
| `setChannelPan` | `automation.recordChannelPan`, `channels.setPan` |
| `setChannelPitch` | `channels.setPitch` |
| `setChannelVolume` | `automation.recordChannelVolume`, `channels.setVolume` |
| `setGridBit` | `channels.clearStepSequence`, `channels.setGridBit`, `channels.setStepSequence` |
| `setStepParameterByIndex` | `channels.setStepParam` |
| `setSwing` | `channels.setSwing` |
| `setTargetFxTrack` | `channels.routeToMixer`, `mixer.linkChannelToTrack` |
| `showCSForm` | — |
| `showEditor` | `plugins.showEditor` |
| `showGraphEditor` | — |
| `soloChannel` | `channels.solo` |
| `updateGraphEditor` | — |

### device

| Native member | Referencing bridge action(s) |
| --- | --- |
| `baseTrackSelect` | — |
| `createRefreshThread` | — |
| `destroyRefreshThread` | — |
| `directFeedback` | — |
| `dispatch` | — |
| `dispatchGetReceiverPortNumber` | — |
| `dispatchReceiverCount` | — |
| `findEventID` | — |
| `flrMidiCC` | — |
| `flrMidiNote` | — |
| `forwardMIDICC` | — |
| `fullRefresh` | — |
| `getDeviceID` | — |
| `getIdleElapsed` | — |
| `getLinkedChannel` | — |
| `getLinkedInfo` | — |
| `getLinkedParamName` | — |
| `getLinkedValue` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.setSlot`, `mixer.snapshot`, `project.snapshot` |
| `getLinkedValueString` | — |
| `getMasterSync` | — |
| `getName` | — |
| `getPortNumber` | — |
| `hardwareRefreshMixerTrack` | — |
| `isAssigned` | — |
| `isDoubleClick` | — |
| `isMidiOutAssigned` | — |
| `linkToLastTweaked` | — |
| `midiOutMsg` | — |
| `midiOutNewMsg` | — |
| `midiOutSysex` | — |
| `processMIDICC` | — |
| `releaseCC` | — |
| `repeatMidiEvent` | — |
| `sendMsgGeneric` | — |
| `setHasMeters` | — |
| `setMasterSync` | — |
| `stopRepeatMidiEvent` | — |

### general

| Native member | Referencing bridge action(s) |
| --- | --- |
| `clearLog` | — |
| `dumpScoreLog` | — |
| `getChangedFlag` | `project.changedFlag`, `project.metadata`, `project.snapshot` |
| `getPrecount` | — |
| `getProjectAuthor` | — |
| `getProjectGenre` | — |
| `getProjectTitle` | — |
| `getRecPPB` | `arrangement.clearSelection`, `arrangement.selectionStatus`, `arrangement.setSelection`, `patterns.setLength`, `project.metadata`, `project.snapshot`, `transport.status` |
| `getRecPPQ` | `channels.setStepParam`, `patterns.setLength`, `playlist.addMarker`, `project.metadata`, `project.snapshot`, `transport.status` |
| `getUndoHistoryCount` | `project.undoHistory` |
| `getUndoHistoryLast` | `project.undoHistory` |
| `getUndoHistoryPos` | `project.undoHistory` |
| `getUndoLevelHint` | `project.undoHistory` |
| `getUseMetronome` | `project.metadata`, `project.snapshot` |
| `getVersion` | `meta.info`, `meta.introspect`, `meta.ping`, `patterns.clone`, `project.metadata`, `project.snapshot`, `project.version` |
| `processRECEvent` | `mixer.setSlot`, `transport.setTempo`, `transport.setTimeSignature` |
| `restoreUndo` | — |
| `restoreUndoLevel` | — |
| `safeToEdit` | `patterns.setLength` |
| `saveUndo` | `project.saveUndo` |
| `setDenominator` | `transport.setTimeSignature` |
| `setNumerator` | `transport.setTimeSignature` |
| `setRecPPQ` | — |
| `setUndoHistoryCount` | — |
| `setUndoHistoryLast` | — |
| `setUndoHistoryPos` | — |
| `undo` | — |
| `undoDown` | `project.redo` |
| `undoUp` | `project.undo` |
| `undoUpDown` | — |

### launchMapPages

| Native member | Referencing bridge action(s) |
| --- | --- |
| `checkMapForHiddenItem` | — |
| `createOverlayMap` | — |
| `getMapCount` | — |
| `getMapItemAftertouch` | — |
| `getMapItemChannel` | — |
| `getMapItemColor` | — |
| `init` | — |
| `length` | — |
| `processMapItem` | — |
| `releaseMapItem` | — |
| `setMapItemTarget` | — |
| `updateMap` | — |

### midi

| Native member | Referencing bridge action(s) |
| --- | --- |
| `EncodeRemoteControlID` | — |

### mixer

| Native member | Referencing bridge action(s) |
| --- | --- |
| `afterRoutingChanged` | `mixer.route`, `mixer.setSendLevel` |
| `armTrack` | `mixer.arm` |
| `automateEvent` | — |
| `deselectAll` | — |
| `enableTrack` | — |
| `enableTrackSlots` | `mixer.setSlotsEnabled` |
| `focusEditor` | — |
| `getActiveEffectIndex` | — |
| `getAutoSmoothEventValue` | — |
| `getCurrentTempo` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `project.metadata`, `project.snapshot`, `transport.setTempo`, `transport.status` |
| `getEqBandCount` | `mixer.checkpointTrack`, `mixer.getEQ`, `mixer.setEQBand` |
| `getEqBandwidth` | `mixer.checkpointTrack`, `mixer.getEQ`, `mixer.setEQBand` |
| `getEqFrequency` | `mixer.checkpointTrack`, `mixer.getEQ`, `mixer.setEQBand`, `mixer.snapshot`, `project.snapshot` |
| `getEqGain` | `mixer.checkpointTrack`, `mixer.getEQ`, `mixer.setEQBand`, `mixer.snapshot`, `project.snapshot` |
| `getEventIDName` | — |
| `getEventIDValueString` | — |
| `getEventValue` | — |
| `getLastPeakVol` | — |
| `getPluginMixLevel` | `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.setSlot` |
| `getPluginMuteState` | — |
| `getRecPPS` | — |
| `getRouteSendActive` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.route`, `mixer.snapshot`, `project.snapshot` |
| `getRouteToLevel` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.setSendLevel` |
| `getSlotColor` | — |
| `getSlotCount` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.loadEffect`, `mixer.setSlot`, `mixer.snapshot`, `mixer.trackInfo`, `plugins.listMixerTrack`, `project.snapshot` |
| `getSongStepPos` | — |
| `getSongTickPos` | — |
| `getTrackColor` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `getTrackCount` | `mixer.count` |
| `getTrackDockSide` | — |
| `getTrackInfo` | — |
| `getTrackName` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.loadEffect`, `mixer.mute`, `mixer.peaks`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `getTrackPan` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `getTrackPeaks` | `mixer.peaks`, `mixer.snapshot`, `project.snapshot` |
| `getTrackPluginId` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.setSlot`, `mixer.snapshot`, `mixer.trackInfo`, `project.snapshot` |
| `getTrackRecordingFileName` | — |
| `getTrackStereoSep` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `getTrackVolume` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `isTrackArmed` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `isTrackAutomationEnabled` | — |
| `isTrackEnabled` | — |
| `isTrackMuteLock` | — |
| `isTrackMuted` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `isTrackPluginValid` | — |
| `isTrackRevPolarity` | — |
| `isTrackSelected` | — |
| `isTrackSlotsEnabled` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.snapshot`, `project.snapshot` |
| `isTrackSolo` | `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.mute`, `mixer.setColor`, `mixer.setName`, `mixer.setPan`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `project.snapshot` |
| `isTrackSwapChannels` | — |
| `linkChannelToTrack` | `mixer.linkChannelToTrack` |
| `linkTrackToChannel` | — |
| `muteTrack` | `mixer.mute` |
| `remoteFindEventValue` | — |
| `revTrackPolarity` | — |
| `selectAll` | — |
| `selectTrack` | — |
| `setActiveTrack` | `mixer.select` |
| `setCurrentTempo` | — |
| `setEqBandwidth` | `mixer.setEQBand` |
| `setEqFrequency` | `mixer.setEQBand` |
| `setEqGain` | `mixer.setEQBand` |
| `setPluginMixLevel` | `mixer.setSlot` |
| `setPluginMuteState` | — |
| `setRouteTo` | `mixer.route`, `mixer.setSendLevel` |
| `setRouteToLevel` | `mixer.setSendLevel` |
| `setSlotColor` | — |
| `setTrackColor` | `mixer.setColor` |
| `setTrackName` | `mixer.setName` |
| `setTrackNumber` | — |
| `setTrackPan` | `mixer.setPan` |
| `setTrackStereoSep` | `mixer.setStereoSep` |
| `setTrackVolume` | `automation.recordMixerVolume`, `mixer.setVolume`, `mixer.setVolumeDb` |
| `soloTrack` | `mixer.solo` |
| `swapTrackChannels` | — |
| `trackCount` | `automation.recordMixerVolume`, `channels.routeToMixer`, `mixer.allTracks`, `mixer.arm`, `mixer.checkpointTrack`, `mixer.count`, `mixer.fxSlots`, `mixer.getEQ`, `mixer.linkChannelToTrack`, `mixer.loadEffect`, `mixer.mute`, `mixer.peaks`, `mixer.route`, `mixer.select`, `mixer.setColor`, `mixer.setEQBand`, `mixer.setName`, `mixer.setPan`, `mixer.setSendLevel`, `mixer.setSlot`, `mixer.setSlotsEnabled`, `mixer.setStereoSep`, `mixer.setVolume`, `mixer.setVolumeDb`, `mixer.snapshot`, `mixer.solo`, `mixer.trackInfo`, `plugins.listMixerTrack`, `project.metadata`, `project.snapshot` |
| `trackNumber` | — |

### patterns

| Native member | Referencing bridge action(s) |
| --- | --- |
| `burnLoop` | — |
| `clearPattern` | `patterns.clear` |
| `clonePattern` | `patterns.clone` |
| `deselectAll` | — |
| `duplicatePatternData` | `patterns.duplicateData` |
| `ensureValidNoteRecord` | — |
| `findFirstNextEmptyPat` | — |
| `getActivePatternGroup` | — |
| `getBlockSetStatus` | — |
| `getChannelLoopStyle` | — |
| `getPatternColor` | `patterns.list`, `patterns.setColor`, `project.snapshot` |
| `getPatternGroupCount` | — |
| `getPatternGroupName` | — |
| `getPatternLength` | `channels.clearStepSequence`, `channels.fillEachNSteps`, `channels.getGridBit`, `channels.getStepParams`, `channels.getStepSequence`, `channels.setGridBit`, `channels.setStepParam`, `channels.setStepSequence`, `patterns.duplicateData`, `patterns.list`, `patterns.setLength`, `project.snapshot` |
| `getPatternName` | `patterns.clear`, `patterns.clone`, `patterns.count`, `patterns.create`, `patterns.current`, `patterns.findByName`, `patterns.jumpNext`, `patterns.jumpPrev`, `patterns.list`, `patterns.move`, `patterns.rename`, `patterns.select`, `project.snapshot` |
| `getPatternsInGroup` | — |
| `incrementPatternLength` | — |
| `isPatternDefault` | `patterns.clone`, `patterns.count`, `patterns.create`, `patterns.findByName`, `patterns.list`, `project.snapshot` |
| `isPatternSelected` | — |
| `jumpToPattern` | `channels.clearStepSequence`, `channels.getStepSequence`, `channels.setStepSequence`, `patterns.jumpNext`, `patterns.jumpPrev`, `patterns.select`, `pianoroll.addArpeggio`, `pianoroll.addChord`, `pianoroll.addNotes`, `pianoroll.clear`, `pianoroll.deleteNotes`, `pianoroll.duplicate`, `pianoroll.humanize`, `pianoroll.quantize`, `pianoroll.read`, `pianoroll.transpose`, `ui.openPianoRoll` |
| `movePattern` | `patterns.move` |
| `patternCount` | `patterns.clone`, `patterns.count`, `patterns.create`, `patterns.findByName`, `patterns.list`, `project.metadata`, `project.snapshot` |
| `patternMax` | `channels.clearStepSequence`, `channels.fillEachNSteps`, `channels.getGridBit`, `channels.getStepParams`, `channels.getStepSequence`, `channels.setGridBit`, `channels.setStepParam`, `channels.setStepSequence`, `patterns.clear`, `patterns.clone`, `patterns.count`, `patterns.create`, `patterns.delete`, `patterns.duplicateData`, `patterns.findByName`, `patterns.jumpNext`, `patterns.list`, `patterns.rename`, `patterns.select`, `patterns.setColor`, `patterns.setLength`, `project.snapshot`, `ui.openPianoRoll` |
| `patternNumber` | `channels.clearStepSequence`, `channels.fillEachNSteps`, `channels.getGridBit`, `channels.getStepParams`, `channels.getStepSequence`, `channels.setGridBit`, `channels.setStepParam`, `channels.setStepSequence`, `patterns.clone`, `patterns.current`, `patterns.jumpNext`, `patterns.jumpPrev`, `patterns.list`, `patterns.move`, `project.metadata`, `project.snapshot` |
| `selectAll` | — |
| `selectPattern` | — |
| `setChannelLoop` | — |
| `setLoopStarterRootNote` | — |
| `setPatternColor` | `patterns.setColor` |
| `setPatternLength` | `patterns.setLength` |
| `setPatternName` | `patterns.clone`, `patterns.create`, `patterns.delete`, `patterns.rename` |

### playlist

| Native member | Referencing bridge action(s) |
| --- | --- |
| `deselectAll` | — |
| `getDisplayZone` | — |
| `getLiveBlockColor` | — |
| `getLiveBlockStatus` | — |
| `getLiveLoopMode` | — |
| `getLivePosSnap` | — |
| `getLiveStatus` | — |
| `getLiveTrigSnap` | — |
| `getLiveTriggerMode` | — |
| `getPerformanceModeState` | — |
| `getSongStartTickPos` | — |
| `getTrackActivityLevel` | — |
| `getTrackActivityLevelVis` | — |
| `getTrackColor` | `playlist.allTracks`, `playlist.muteTrack`, `playlist.setTrackColor`, `playlist.setTrackName`, `playlist.soloTrack`, `playlist.trackInfo` |
| `getTrackName` | `playlist.allTracks`, `playlist.muteTrack`, `playlist.setTrackColor`, `playlist.setTrackName`, `playlist.soloTrack`, `playlist.trackInfo` |
| `getVisTimeBar` | — |
| `getVisTimeStep` | — |
| `getVisTimeTick` | — |
| `incLiveLoopMode` | — |
| `incLivePosSnap` | — |
| `incLiveTrigMode` | — |
| `incLiveTrigSnap` | — |
| `isTrackMuteLock` | — |
| `isTrackMuted` | `playlist.allTracks`, `playlist.muteTrack`, `playlist.setTrackColor`, `playlist.setTrackName`, `playlist.soloTrack`, `playlist.trackInfo` |
| `isTrackSelected` | — |
| `isTrackSolo` | `playlist.allTracks`, `playlist.muteTrack`, `playlist.setTrackColor`, `playlist.setTrackName`, `playlist.soloTrack`, `playlist.trackInfo` |
| `liveBlockNumToTime` | — |
| `liveDisplayZone` | — |
| `liveTimeToBlockNum` | — |
| `lockDisplayZone` | — |
| `muteTrack` | `playlist.muteTrack` |
| `muteTrackLock` | — |
| `refreshLiveClips` | `playlist.refresh` |
| `scrollTo` | — |
| `selectAll` | — |
| `selectTool` | `playlist.selectTool` |
| `selectTrack` | — |
| `setTrackColor` | `playlist.setTrackColor` |
| `setTrackName` | `playlist.setTrackName` |
| `soloTrack` | `playlist.soloTrack` |
| `trackCount` | `playlist.allTracks`, `playlist.listClips`, `playlist.trackCount` |
| `triggerLiveClip` | — |

### plugins

| Native member | Referencing bridge action(s) |
| --- | --- |
| `getColor` | — |
| `getName` | — |
| `getPadInfo` | `plugins.fpcPads` |
| `getParamCount` | `plugins.findParam`, `plugins.listMixerTrack`, `plugins.paramCount`, `plugins.params` |
| `getParamName` | `plugins.findParam`, `plugins.getParam`, `plugins.params`, `plugins.setParamValue` |
| `getParamValue` | `plugins.findParam`, `plugins.getParam`, `plugins.params`, `plugins.setParamValue` |
| `getParamValueString` | `plugins.getParam`, `plugins.params`, `plugins.setParam`, `plugins.setParamValue` |
| `getPluginName` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.loadEffect`, `mixer.setSlot`, `mixer.snapshot`, `mixer.trackInfo`, `plugins.listMixerTrack`, `plugins.name`, `project.snapshot` |
| `getPresetCount` | `plugins.presetCount` |
| `isValid` | `mixer.allTracks`, `mixer.checkpointTrack`, `mixer.fxSlots`, `mixer.loadEffect`, `mixer.setSlot`, `mixer.snapshot`, `mixer.trackInfo`, `plugins.findParam`, `plugins.fpcPads`, `plugins.getParam`, `plugins.isValid`, `plugins.listMixerTrack`, `plugins.name`, `plugins.nextPreset`, `plugins.paramCount`, `plugins.params`, `plugins.presetCount`, `plugins.prevPreset`, `plugins.setParam`, `plugins.setParamValue`, `project.snapshot` |
| `nextPreset` | `plugins.nextPreset` |
| `prevPreset` | `plugins.prevPreset` |
| `setParamValue` | `automation.recordPluginParam`, `plugins.setParam`, `plugins.setParamValue` |

### screen

| Native member | Referencing bridge action(s) |
| --- | --- |
| `addMeter` | — |
| `addTextLine` | — |
| `animateText` | — |
| `blank` | — |
| `deInit` | — |
| `displayBar` | — |
| `displayText` | — |
| `displayTimedText` | — |
| `drawRect` | — |
| `drawText` | — |
| `eraseRect` | — |
| `fillRect` | — |
| `findTextLine` | — |
| `getScreenActiveCounter` | — |
| `hideMenu` | — |
| `init` | — |
| `isBlanked` | — |
| `isUnBlank` | — |
| `keepDisplayActive` | — |
| `menuItemClick` | — |
| `menuNext` | — |
| `menuPrev` | — |
| `menuShowing` | — |
| `removeTextLine` | — |
| `setScreenActiveCounter` | — |
| `setup` | — |
| `unBlank` | — |
| `update` | — |

### transport

| Native member | Referencing bridge action(s) |
| --- | --- |
| `continuousMove` | — |
| `continuousMovePos` | — |
| `fastForward` | — |
| `getHWBeatLEDState` | — |
| `getLoopMode` | `project.metadata`, `project.snapshot`, `transport.setLoopMode`, `transport.status` |
| `getSongLength` | `transport.length` |
| `getSongPos` | `arrangement.playTime`, `project.snapshot`, `transport.setPosition`, `transport.status` |
| `getSongPosHint` | — |
| `globalTransport` | `project.save`, `transport.jog`, `transport.setRecordingOptions`, `transport.stepEdit`, `transport.tapTempo`, `transport.toggleCountdownBeforeRec`, `transport.toggleMetronome` |
| `isPlaying` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `mixer.peaks`, `mixer.snapshot`, `project.metadata`, `project.snapshot`, `transport.setTempo`, `transport.start`, `transport.status` |
| `isRecording` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `project.metadata`, `project.snapshot`, `transport.record`, `transport.setTempo`, `transport.start`, `transport.status` |
| `markerJumpJog` | — |
| `markerSelJog` | — |
| `record` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `transport.record` |
| `rewind` | — |
| `setLoopMode` | `transport.setLoopMode` |
| `setPlaybackSpeed` | `transport.setPlaybackSpeed` |
| `setSongPos` | `transport.setPosition` |
| `start` | `transport.start` |
| `stop` | `transport.stop` |

### ui

| Native member | Referencing bridge action(s) |
| --- | --- |
| `closeActivePopupMenu` | — |
| `closeAllMenu` | — |
| `copy` | — |
| `crDisplayRect` | — |
| `cut` | — |
| `delete` | — |
| `down` | — |
| `enter` | — |
| `escape` | — |
| `getFocused` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `transport.record`, `transport.start`, `transport.stop`, `ui.focusedWindow` |
| `getFocusedFormCaption` | `ui.focusedWindow` |
| `getFocusedFormID` | `ui.focusedWindow` |
| `getFocusedNodeCaption` | — |
| `getFocusedNodeFileType` | — |
| `getFocusedPluginName` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `transport.record`, `transport.start`, `transport.stop` |
| `getHintMsg` | — |
| `getHintValue` | — |
| `getProgTitle` | — |
| `getSnapMode` | `ui.snapMode` |
| `getStepEditMode` | `transport.stepEdit` |
| `getTimeDispMin` | — |
| `getVersion` | `meta.info`, `meta.introspect`, `meta.ping` |
| `getVisible` | — |
| `hideWindow` | `ui.hideWindow` |
| `horZoom` | — |
| `insert` | — |
| `isBrowserAutoHide` | — |
| `isClosing` | — |
| `isInPopupMenu` | `ui.focusedWindow` |
| `isLoopRecEnabled` | — |
| `isMetronomeEnabled` | — |
| `isPrecountEnabled` | — |
| `isStartOnInputEnabled` | — |
| `jog` | — |
| `jog2` | — |
| `launchAudioEditor` | `mixer.loadEffect` |
| `left` | — |
| `miDisplayDockRect` | — |
| `miDisplayRect` | — |
| `moveJog` | — |
| `navigateBrowser` | `ui.browserNavigate` |
| `navigateBrowserMenu` | — |
| `navigateBrowserTabs` | `ui.browserNavigate` |
| `next` | — |
| `nextWindow` | — |
| `no` | — |
| `openEventEditor` | `ui.openPianoRoll` |
| `paste` | — |
| `previewBrowserMenuItem` | — |
| `previous` | — |
| `right` | — |
| `scrollWindow` | — |
| `selectBrowserMenuItem` | — |
| `selectWindow` | — |
| `setBrowserAutoHide` | — |
| `setFocused` | `automation.recordChannelPan`, `automation.recordChannelVolume`, `automation.recordMixerVolume`, `automation.recordPluginParam`, `automation.recordTempo`, `pianoroll.addArpeggio`, `pianoroll.addChord`, `pianoroll.addNotes`, `pianoroll.clear`, `pianoroll.deleteNotes`, `pianoroll.duplicate`, `pianoroll.humanize`, `pianoroll.quantize`, `pianoroll.read`, `pianoroll.transpose`, `transport.record`, `transport.start`, `transport.stop`, `ui.showWindow` |
| `setHintMsg` | `ui.hint` |
| `setSnapMode` | `ui.snapMode` |
| `setStepEditMode` | — |
| `setTimeDispMin` | — |
| `showNotification` | — |
| `showPicker` | `ui.showPicker` |
| `showWindow` | `pianoroll.addArpeggio`, `pianoroll.addChord`, `pianoroll.addNotes`, `pianoroll.clear`, `pianoroll.deleteNotes`, `pianoroll.duplicate`, `pianoroll.humanize`, `pianoroll.quantize`, `pianoroll.read`, `pianoroll.transpose`, `ui.showWindow` |
| `snapMode` | `ui.snapMode` |
| `snapOnOff` | — |
| `strip` | — |
| `stripHold` | — |
| `stripJog` | — |
| `toggleBrowserNode` | — |
| `up` | — |
| `verZoom` | — |
| `yes` | — |

### utils

| Native member | Referencing bridge action(s) |
| --- | --- |
| `ColorToHex` | — |
| `ColorToRGB` | — |
| `DivModU` | — |
| `FadeColor` | — |
| `GetNoteName` | — |
| `HSVtoRGB` | — |
| `InterNoSwap` | — |
| `KnobAccelToRes2` | — |
| `LightenColor` | — |
| `Limited` | — |
| `OffsetRect` | — |
| `RGBToColor` | — |
| `RGBToHSV` | — |
| `RGBToHSVColor` | — |
| `RectOverlap` | — |
| `RectOverlapEqual` | — |
| `Sign` | — |
| `SignOf` | — |
| `SwapInt` | — |
| `TClipLauncherLastClip` | — |
| `TRect` | — |
| `VolTodB` | — |
| `Zeros` | — |
| `Zeros_Strict` | — |

## Bridge action to direct host references

Qualification labels apply to the tested fixture and parameter cases only, not every argument or code path. Live read response is not independent proof of every returned field. Legacy staging rows are not equivalent to the protected typed score callback. Source-level literal call references in the tool modules; helper functions are shown as well as registered tool names. Dynamic calls, wrappers, batch actions and indirect Python call paths are not fully resolved by this static map. Use [TOOLS.md](TOOLS.md) for registered tools and [Batch 04](BATCH04.md) for actual test disposition.

| Native action | Handler | Direct host reference(s) | Qualification status |
| --- | --- | --- | --- |
| `arrangement.clearSelection` | `h_arr_clear_selection` | `_section`, `arrangement_clear_selection`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `arrangement.current` | `h_arr_current` | `arrangement_current`, `register` | Unavailable identity/list; corrected host reports unknown; prior placeholder response |
| `arrangement.jumpMarker` | `h_arr_jump_marker` | `arrangement_jump_marker`, `register` | Live positive with a live marker: jump moved the playhead (fresh position readback), 2026-12-19; requires an existing marker |
| `arrangement.list` | `h_arr_list` | `arrangement_list`, `register` | Unavailable identity/list; corrected host reports unknown; prior placeholder response |
| `arrangement.playTime` | `h_arr_play_time` | `arrangement_play_time`, `register` | Live read response |
| `arrangement.select` | `h_arr_select` | `arrangement_select`, `register` | Unsupported switching |
| `arrangement.selectionStatus` | `h_arr_selection_status` | `_section`, `_selection_status` | Live Batch 04 |
| `arrangement.setSelection` | `h_arr_set_selection` | `_section`, `arrangement_set_selection`, `arrangement_set_selection_ticks`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `automation.recordChannelPan` | `h_automation_record_channel_pan` | `automation_record_channel_pan`, `register` | Restricted: recording-filter intent cannot be independently verified |
| `automation.recordChannelVolume` | `h_automation_record_channel_volume` | `automation_record_channel_volume`, `register` | Restricted: recording-filter intent cannot be independently verified |
| `automation.recordMixerVolume` | `h_automation_record_mixer_volume` | `automation_record_mixer_volume`, `register` | Restricted: recording-filter intent cannot be independently verified |
| `automation.recordPluginParam` | `h_automation_record_plugin_param` | `automation_record_plugin_param`, `register` | Restricted: recording-filter intent cannot be independently verified |
| `automation.recordTempo` | `h_automation_record_tempo` | `automation_record_tempo`, `register` | Restricted: recording-filter intent cannot be independently verified |
| `channels.all` | `h_channels_all` | `channel_all`, `mixer_bulk`, `mixer_organize`, `read_channels`, `register` | Additional existing-generation read response; not changed-native qualification |
| `channels.clearStepSequence` | `h_channels_clear_step_sequence` | `channel_clear_step_sequence`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.count` | `h_channels_count` | `channel_count`, `register` | Live read response |
| `channels.fillEachNSteps` | `h_channels_fill_steps` | `channel_fill_steps`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.getGridBit` | `h_channels_get_grid_bit` | `channel_get_grid_bit`, `register` | Live Batch 04 |
| `channels.getStepParams` | `h_channels_get_step_params` | `channel_get_step_params`, `register` | Live Batch 04 |
| `channels.getStepSequence` | `h_channels_get_step_sequence` | `channel_get_step_sequence`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.getSwing` | `h_channels_get_swing` | `channel_get_swing`, `register` | Live read response |
| `channels.info` | `h_channels_info` | `channel_info`, `register` | Live Batch 04 |
| `channels.mute` | `h_channels_mute` | `channel_mute`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `channels.quickQuantize` | `h_channels_quick_quantize` | `channel_quick_quantize`, `register` | Restricted: native note readback unavailable; use score quantize |
| `channels.rerollLoopStarter` | `h_channels_reroll_loop_starter` | `channel_reroll_loop_starter`, `register` | Live dispatch, 2026-12-19; bounded: native IndexError (no-op) on the step-less Sampler channel and no loop-starter getter exists; receipt reconciled after fresh reads established no observable change |
| `channels.routeToMixer` | `h_channels_route_to_mixer` | `channel_route_to_mixer`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.select` | `h_channels_select` | `channel_select`, `register` | Live selection/window used in native channel reorder and callback qualification, 2026-12-18 |
| `channels.selected` | `h_channels_selected` | `channel_selected`, `register` | Live read response |
| `channels.setColor` | `h_channels_set_color` | `channel_set_color`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `channels.setGridBit` | `h_channels_set_grid_bit` | `channel_set_grid_bit`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.setName` | `h_channels_set_name` | `channel_set_name`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `channels.setPan` | `h_channels_set_pan` | `channel_set_pan`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `channels.setPitch` | `h_channels_set_pitch` | `channel_set_pitch`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `channels.setStepParam` | `h_channels_set_step_param` | `channel_set_step_param`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.setStepSequence` | `h_channels_set_step_sequence` | `channel_set_step_sequence`, `gen_emit_drum_pattern_step_seq`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `channels.setSwing` | `h_channels_set_swing` | `channel_set_swing`, `register` | Live reversible 0 to 0.25 to 0, independent readback, 2026-12-18 |
| `channels.setVolume` | `h_channels_set_volume` | `channel_set_volume`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `channels.solo` | `h_channels_solo` | `channel_solo`, `register` | Live dispatch acknowledged, 2026-12-19; bounded: `isChannelSolo` reports true before and after solo/unsolo requests on the single-channel fixture and after a pristine fixture reload, so a state change and unsolo are not establishable on this fixture (API 45 semantics) |
| `channels.triggerNote` | `h_channels_trigger_note` | `channel_trigger_note`, `register` | Live trigger and velocity-0 note-off with acknowledged receipts, 2026-12-19; no persistent project change |
| `meta.info` | `h_meta_info` | `fl_bridge_info`, `register` | Additional existing-generation read response; not changed-native qualification |
| `meta.introspect` | `h_meta_introspect` | `fl_introspect`, `register` | Live Batch 04 |
| `meta.ping` | `h_meta_ping` | `project_save`, `register` | Live Batch 04 |
| `mixer.allTracks` | `h_mixer_all_tracks` | `mixer_all_tracks`, `mixer_bulk`, `mixer_compare_masking`, `mixer_organize`, `read_layout`, `register` | Live read response |
| `mixer.arm` | `h_mixer_arm` | `mixer_arm`, `register` | Live arm/disarm with independent `isTrackArmed` readback; global recording stayed off, 2026-12-19 |
| `mixer.checkpointTrack` | `h_mixer_checkpoint_track` | — | Live independent mixer checkpoint; exact restored unused-insert state, 2026-12-18 |
| `mixer.colorValue` | `h_mixer_color_value` | `mixer_bulk`, `register` | Live strict RGB color conversion, 2026-12-18 |
| `mixer.count` | `h_mixer_count` | `mixer_count`, `register` | Live read response |
| `mixer.fxSlots` | `h_mixer_fx_slots` | `_eq2_limiter_slots`, `mixer_apply_chain`, `mixer_fx_slots`, `register` | Live read response |
| `mixer.getEQ` | `h_mixer_get_eq` | `_read_master_state`, `mixer_auto_match_reference`, `mixer_auto_unmask`, `mixer_get_eq`, `register` | Live read response |
| `mixer.linkChannelToTrack` | `h_mixer_link_channel` | `mixer_link_to_channel`, `register` | Corrected matching-script live qualification (96 PPQ, 4/4, single channel) |
| `mixer.loadEffect` | `h_mixer_load_effect` | `mixer_load_effect`, `register` | Live: Fruity Delay 3 loaded from the install-side factory preset (an earlier unrecorded crashed run had occupied slot 0; the recorded load appended slot 1 — disclosed double-apply; both instances qualified), 2026-12-19; no unload action exists, so the fixture is restored by project reload; cross-drive typed resolver defect fixed in source (factory same-name retry and FL-drive staging) with regression tests |
| `mixer.mute` | `h_mixer_mute` | `mixer_mute`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `mixer.peaks` | `h_mixer_peaks` | `_watch_peaks`, `mixer_peaks`, `register` | Live idle track and all-track meter responses, 2026-12-17 |
| `mixer.route` | `h_mixer_route` | `mixer_route`, `register` | Live unused-insert master route disable and restore, independent readback, 2026-12-18 |
| `mixer.select` | `h_mixer_select` | `mixer_select`, `register` | Live dispatch acknowledged with echoed selection, 2026-12-19; no independent active-track getter in the API 45 mapping, so readback stays dependent |
| `mixer.setColor` | `h_mixer_set_color` | `mixer_set_color`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `mixer.setEQBand` | `h_mixer_set_eq_band` | `mixer_set_eq_band`, `register` | Live normalized band-0 gain 0.5 to 0.6 to 0.5; other parameters conditional, 2026-12-18 |
| `mixer.setName` | `h_mixer_set_name` | `mixer_set_name`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `mixer.setPan` | `h_mixer_set_pan` | `mixer_set_pan`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `mixer.setSendLevel` | `h_mixer_set_send_level` | `mixer_set_send_level`, `register` | Live unused-insert master send 0.8 to 0.5 to 0.8; other routes conditional, 2026-12-18 |
| `mixer.setSlot` | `h_mixer_set_slot` | `mixer_set_slot`, `register` | Live enable/mix round trips with fresh slot readback and exact restoration, 2026-12-19 |
| `mixer.setSlotsEnabled` | `h_mixer_set_slots_enabled` | `mixer_set_slots_enabled`, `register` | Live empty-rack bypass and restore; loaded-effect behavior conditional, 2026-12-18 |
| `mixer.setStereoSep` | `h_mixer_set_stereo_sep` | `mixer_set_stereo_separation`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `mixer.setVolume` | `h_mixer_set_volume` | `mixer_set_volume`, `register` | Prior representative evidence |
| `mixer.setVolumeDb` | `h_mixer_set_volume_db` | `mixer_set_volume_db`, `register` | Live: -6/+3 dB with independent readback and complete insert restoration; other ranges conditional |
| `mixer.snapshot` | `h_mixer_snapshot` | `mixer_diagnose`, `mixer_gain_stage`, `register` | Additional existing-generation read response; not changed-native qualification |
| `mixer.solo` | `h_mixer_solo` | `_capture_solo`, `mixer_compare_masking`, `mixer_solo`, `register` | Live solo/unsolo with independent `isTrackSolo` readback, 2026-12-19 |
| `mixer.trackInfo` | `h_mixer_track_info` | `_read_master_state`, `mixer_auto_match_reference`, `mixer_set_volume_db`, `mixer_track_info`, `register` | Live Batch 04 |
| `patterns.clear` | `h_patterns_clear` | `pattern_clear`, `register` | Live with modal finding, 2026-12-19: clearPattern opened a modal Confirm on FL 26.2.1.5875 (the clear-at-once docstring claim is wrong for this build); the modal blocks the controller and starves the heartbeat until answered; independent score read confirmed the cleared pattern |
| `patterns.clone` | `h_patterns_clone` | `pattern_clone`, `register` | Live: the clone landed adjacent to the source and its 16-note content matched the source by independent score read, 2026-12-19 |
| `patterns.count` | `h_patterns_count` | `pattern_count`, `register` | Live Batch 04 |
| `patterns.create` | `h_patterns_create` | `pattern_create`, `register` | Live Batch 04 |
| `patterns.current` | `h_patterns_current` | `pattern_current`, `register` | Live Batch 04 |
| `patterns.delete` | `h_patterns_delete` | `pattern_delete`, `register` | Soft rename only; no native deletion |
| `patterns.duplicateData` | `h_patterns_duplicate_data` | `pattern_duplicate_data`, `register` | Live: duplicatePatternData duplicates data in place (16 to 32 notes, length 32) with score readback, 2026-12-19 |
| `patterns.findByName` | `h_patterns_find_by_name` | `pattern_find_by_name`, `register` | Live pattern lookup, 2026-12-17 |
| `patterns.jumpNext` | `h_patterns_jump_next` | `pattern_jump_to_next`, `register` | Live next-pattern selection, independent readback, 2026-12-18 |
| `patterns.jumpPrev` | `h_patterns_jump_prev` | `pattern_jump_to_previous`, `register` | Live previous-pattern selection, independent readback, 2026-12-18 |
| `patterns.list` | `h_patterns_list` | `pattern_list`, `register` | Live Batch 04 |
| `patterns.move` | `h_patterns_move` | `pattern_move`, `register` | Live relative move up/down of the selected pattern with the returned current-pattern readback and restoration, 2026-12-19; index lists renumber on move, so the recorded index lists do not independently evidence the order change |
| `patterns.rename` | `h_patterns_rename` | `pattern_rename`, `register` | Live Batch 04 |
| `patterns.select` | `h_patterns_select` | `pattern_select`, `register` | Live selection of patterns 1 and 2 |
| `patterns.setColor` | `h_patterns_set_color` | `pattern_set_color`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `patterns.setLength` | `h_patterns_set_length` | `pattern_set_length`, `register` | Live revision 2: 192 PPQ, 3/4, 7/2 and 7/8, all three units, 1/512 boundaries, invalid input refusals; prior 96 PPQ / 4/4 also qualified |
| `pianoroll.addArpeggio` | `h_pianoroll_add_arpeggio` | — | Legacy staging; typed callback tested separately |
| `pianoroll.addChord` | `h_pianoroll_add_chord` | — | Legacy staging; typed callback tested separately |
| `pianoroll.addNotes` | `h_pianoroll_add_notes` | — | Legacy staging; typed callback tested separately |
| `pianoroll.clear` | `h_pianoroll_clear` | — | Legacy staging; typed callback tested separately |
| `pianoroll.deleteNotes` | `h_pianoroll_delete_notes` | — | Legacy staging; typed callback tested separately |
| `pianoroll.duplicate` | `h_pianoroll_duplicate` | — | Legacy staging; typed callback tested separately |
| `pianoroll.humanize` | `h_pianoroll_humanize` | — | Legacy staging; typed callback tested separately |
| `pianoroll.quantize` | `h_pianoroll_quantize` | — | Legacy staging; typed callback tested separately |
| `pianoroll.read` | `h_pianoroll_read` | — | Legacy staging; typed callback tested separately |
| `pianoroll.transpose` | `h_pianoroll_transpose` | — | Legacy staging; typed callback tested separately |
| `playlist.addMarker` | `h_playlist_add_marker` | `playlist_add_marker`, `register` | Live: addAutoTimeMarker added a named marker at bar 1 (marker-list readback); no native marker deletion, so restoration is by project reload, 2026-12-19 |
| `playlist.allTracks` | `h_playlist_all_tracks` | `playlist_all_tracks`, `register` | Additional existing-generation read response; not changed-native qualification |
| `playlist.deleteClip` | `h_playlist_delete_clip` | `playlist_delete_clip`, `register` | Unsupported native deletion |
| `playlist.deleteMarker` | `h_playlist_delete_marker` | `playlist_delete_marker`, `register` | Unsupported native deletion |
| `playlist.listClips` | `h_playlist_list_clips` | `playlist_list_clips`, `register` | Unsupported native clip enumeration |
| `playlist.listMarkers` | `h_playlist_list_markers` | `playlist_list_markers`, `register` | Live read response |
| `playlist.muteTrack` | `h_playlist_mute_track` | `playlist_mute_track`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `playlist.placePattern` | `h_playlist_place_pattern` | `playlist_place_pattern`, `register` | Unsupported native placement |
| `playlist.refresh` | `h_playlist_refresh` | `playlist_refresh`, `register` | Live dispatch acknowledged in standard (non-performance) mode with no observable project change, 2026-12-19; the live-clips effect stays conditional on a performance-mode fixture |
| `playlist.selectTool` | `h_playlist_select_tool` | `playlist_select_tool`, `register` | Live: pencil/select tool switches acknowledged and operator-confirmed visually, 2026-12-19; no native selected-tool getter |
| `playlist.setTrackColor` | `h_playlist_set_track_color` | `playlist_set_track_color`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `playlist.setTrackName` | `h_playlist_set_track_name` | `playlist_set_track_name`, `register` | Live reversible control; independent readback and restoration, 2026-12-18 |
| `playlist.soloTrack` | `h_playlist_solo_track` | `playlist_solo_track`, `register` | Live solo/unsolo with independent is_solo readback, 2026-12-19 |
| `playlist.trackCount` | `h_playlist_count` | `playlist_track_count`, `register` | Live read response |
| `playlist.trackInfo` | `h_playlist_track_info` | `playlist_track_info`, `register` | Live read response |
| `plugins.findParam` | `h_plugins_find_param` | `_apply_eq2_limiter_plan`, `_read_eq2_limiter_state`, `displays`, `plugin_find_param`, `register`, `write_all` | Live positive on loaded Fruity Delay 3 (4 matches for "time"), 2026-12-19; prior no-plugin negative response retained |
| `plugins.fpcPads` | `h_plugins_fpc_pads` | `plugin_fpc_pads`, `register` | Live on an operator-loaded FPC generator (2026-12-19): 32 pads enumerated deterministically (16 assigned semitone/color, 16 empty); out-of-range index refused (recorded unknown pending the rejected-refusal source fix); `plugins.isValid/name` confirmed the FPC identity |
| `plugins.getParam` | `h_plugins_get_param` | `_read_eq2_limiter_state`, `displays`, `plugin_get_param`, `register` | Live positive on loaded Fruity Delay 3 with value and display-string readback, 2026-12-19; prior no-plugin negative response retained |
| `plugins.isValid` | `h_plugins_is_valid` | `plugin_is_valid`, `register` | Live positive on loaded Fruity Delay 3 and negative on empty slots, 2026-12-19 |
| `plugins.listMixerTrack` | `h_plugins_list_mixer_track` | `plugin_list_mixer_track`, `register` | Additional existing-generation read response; not changed-native qualification |
| `plugins.name` | `h_plugins_name` | `plugin_name`, `plugin_patch_morph`, `register` | Live positive on loaded Fruity Delay 3, 2026-12-19; prior no-plugin negative response retained |
| `plugins.nextPreset` | `h_plugins_next_preset` | `plugin_next_preset`, `register` | Live preset navigation with parameter-snapshot change evidence, 2026-12-19; preset-name getter unavailable so exact preset indexing stays unknown |
| `plugins.paramCount` | `h_plugins_param_count` | `plugin_param_count`, `register` | Live positive on loaded Fruity Delay 3 (26), 2026-12-19; prior no-plugin negative response retained |
| `plugins.params` | `h_plugins_params` | `plugin_params`, `register` | Live positive on loaded Fruity Delay 3 (26 named parameters), 2026-12-19; prior no-plugin negative response retained |
| `plugins.presetCount` | `h_plugins_preset_count` | `plugin_preset_count`, `register` | Live positive on loaded Fruity Delay 3 (10), 2026-12-19; prior no-plugin negative response retained |
| `plugins.prevPreset` | `h_plugins_prev_preset` | `plugin_prev_preset`, `register` | Live preset navigation with parameter-snapshot evidence, 2026-12-19; return to a loaded .fst init state is not establishable because the preset index/name is unreadable |
| `plugins.setParam` | `h_plugins_set_param` | `plugin_set_param`, `register` | Live normalized set with independent value/display readback and restoration, 2026-12-19 |
| `plugins.setParamValue` | `h_plugins_set_param_value` | `plugin_set_param_value`, `register` | Live real-unit set (60% verified true) with readback and restoration, 2026-12-19; out-of-range target (120% on a capped parameter) leaves the value unchanged and reports verified false |
| `plugins.setPreset` | `h_plugins_set_preset` | `plugin_set_preset`, `register` | Unsupported on API 45 (plugins.setPreset is not exposed); the documented next/prev navigation is qualified; the zero-action refusal records a blocking unknown receipt (host finding), 2026-12-19 |
| `plugins.showEditor` | `h_plugins_show_editor` | `plugin_show_editor`, `register` | Live show/hide dispatches with operator-visual confirmation of the Fruity Delay 3 editor appearing/disappearing, 2026-12-19; top-level window enumeration cannot observe the child editor window and contributes no readback |
| `project.changedFlag` | `h_project_changed_flag` | `_changed_flag_check`, `check`, `project_changed_flag`, `project_save`, `register` | Live read response |
| `project.loadStatus` | `h_project_load_status` | `project_load_status`, `register` | Live read response |
| `project.metadata` | `h_project_metadata` | `_changed_flag_check`, `check`, `fl_session_console`, `piano_roll_export_midi`, `project_metadata`, `register`, `song_to_dnb_flip` | Prior representative evidence |
| `project.new` | `h_project_new` | `project_new`, `register` | Structural change; not exercised |
| `project.open` | `h_project_open` | `project_open`, `register` | Structural change; not exercised |
| `project.redo` | `h_project_redo` | `project_redo`, `register` | Live: undoDown dispatched with the undo-level hint returning (2/7 back to 1/7) and project state intact, 2026-12-19; getUndoHistoryPos on this build does not move as its name suggests (observation recorded) |
| `project.render` | `h_project_render` | — | Prior representative evidence |
| `project.save` | `h_project_save` | `project_save`, `register` | Prior representative evidence |
| `project.saveAs` | `h_project_save_as` | `project_save_as`, `register` | Rejected; native Save As unavailable |
| `project.saveUndo` | `h_project_save_undo` | `_apply_eq2_limiter_plan`, `mixer_apply_intent`, `mixer_auto_fix`, `mixer_auto_match_reference`, `mixer_auto_unmask`, `mixer_bulk`, `mixer_organize`, `mixer_setup_send`, `mixer_setup_sidechain`, `plugin_patch_morph`, `plugin_shape_sound`, `project_save_undo`, `register` | Live: saveUndo grew the undo history 6 to 7 with history readback, 2026-12-19 |
| `project.snapshot` | `h_project_snapshot` | `project_snapshot`, `register` | Live structured snapshot, 2026-12-17 |
| `project.undo` | `h_project_undo` | `project_undo`, `register` | Live: undoUp dispatched with the undo-level hint moving (1/6 to 2/7) and project state intact, 2026-12-19; getUndoHistoryPos on this build does not move as its name suggests (observation recorded) |
| `project.undoHistory` | `h_project_undo_history` | `project_undo_history`, `register` | Live read response |
| `project.version` | `h_project_version` | `project_version`, `register` | Live read response |
| `transport.jog` | `h_transport_jog` | `register`, `transport_jog` | Live dispatch with acknowledged receipts, 2026-12-19; bounded: on the empty one-bar song fixture a press moved to the region end (383 ticks) and clamped, so general step-unit semantics are not established and the typed "16th-note steps" description did not match observed behavior |
| `transport.length` | `h_transport_length` | `register`, `transport_song_length` | Live read response |
| `transport.record` | `h_transport_record` | `register`, `transport_record` | Recording authorization/fixture required |
| `transport.recordingOptions` | `h_transport_recording_options` | `register`, `transport_recording_options` | Live read response |
| `transport.setLoopMode` | `h_transport_set_loop_mode` | `_section`, `register`, `transport_set_loop_mode` | Live song/pattern/song round trip; independent reconciled readback, 2026-12-18 |
| `transport.setPlaybackSpeed` | `h_transport_set_playback_speed` | `register`, `transport_set_playback_speed` | Live: 1.25x speed change operator-confirmed audibly with 1.0 restoration and stopped transport, 2026-12-19; no native speed getter |
| `transport.setPosition` | `h_transport_set_position` | `_section`, `register`, `transport_set_position` | Live: stopped absolute tick seeks 96/192/0, restored original transport; other units and boundaries conditional |
| `transport.setRecordingOptions` | `h_transport_set_recording_options` | `register`, `transport_set_recording_options` | Live revision 3 native round trip; combined set, idempotent repeat, independent readback and restoration, 2026-12-19; overdub has no native getter |
| `transport.setTempo` | `h_transport_set_tempo` | `register`, `transport_set_tempo` | Prior representative evidence |
| `transport.setTimeSignature` | `h_transport_set_time_signature` | `register`, `transport_set_time_signature` | Live positive 4/4→3/4→4/4, 2026-12-19: uncertain dispatch receipt reconciled by inspected operator disposition, fresh quarters-per-bar/PPB reads, and independent score-script numerator/denominator pair readback ([3,4], [4,4]); the 16-note score multiset stayed unchanged. Invalid inputs remain rejected |
| `transport.start` | `h_transport_start` | `_capture_solo`, `_watch_peaks`, `mixer_compare_masking`, `mixer_listen`, `register`, `transport_play` | Live playback start with fresh `isPlaying` readback, 2026-12-19; Record-armed refusal unchanged |
| `transport.status` | `h_transport_status` | `_capture_solo`, `_section`, `_watch_peaks`, `mixer_apply_intent`, `mixer_compare_masking`, `mixer_listen`, `piano_roll_export_midi`, `register`, `transport_status` | Live Batch 04 |
| `transport.stepEdit` | `h_transport_step_edit` | `register`, `transport_step_edit` | Live: on/off with independent switch readback; observed switch to Pattern mode, subsequently restored Song mode; passthrough conditional |
| `transport.stop` | `h_transport_stop` | `_capture_solo`, `_section`, `_watch_peaks`, `mixer_compare_masking`, `mixer_listen`, `register`, `transport_stop` | Live stop with fresh `isPlaying` readback and position restoration, 2026-12-19 |
| `transport.tapTempo` | `h_transport_tap_tempo` | `register`, `transport_tap_tempo` | Live four spaced pulses moved the tempo (126→137.0, retained evidence) with restoration via the qualified setter, 2026-12-19; rapid unspaced taps had no observed effect |
| `transport.toggleCountdownBeforeRec` | `h_transport_toggle_countdown` | `register`, `transport_toggle_countdown_before_recording` | Live: toggle on/off with independent readback and restoration |
| `transport.toggleMetronome` | `h_transport_toggle_metronome` | `register`, `transport_toggle_metronome` | Live: toggle on/off with independent readback and restoration |
| `ui.browserNavigate` | `h_ui_browser_navigate` | `register`, `ui_browser_navigate` | Live dispatch with focused-node caption readback (captions recorded during the visual session; the retained evidence row was lost to a file overwrite), 2026-12-19; operator-confirmed the selection movement |
| `ui.browserSelect` | `h_ui_browser_select` | `register`, `ui_browser_select` | Live toggle on the highlighted node with operator-visual confirmation, 2026-12-19; select and preview actions stay conditional (content-load risk) |
| `ui.focusedWindow` | `h_ui_focused` | `register`, `ui_focused_window` | Live focused-window response, 2026-12-17 |
| `ui.hideWindow` | `h_ui_hide_window` | `register`, `ui_hide_window` | Live: browser window hidden and restored via showWindow with operator-visual confirmation, 2026-12-19 |
| `ui.hint` | `h_ui_hint` | `register`, `ui_hint` | Live: setHintMsg dispatched and the operator confirmed the exact hint text appeared; no hint getter exists, 2026-12-19 |
| `ui.openPianoRoll` | `h_ui_open_piano_roll` | `register`, `ui_open_piano_roll_for_channel` | Live Batch 04 |
| `ui.scrollToChannel` | `h_ui_scroll_to_channel` | `register`, `ui_scroll_to_channel` | Live dispatch with selection verification (channel 0) and operator-confirmed rack highlight, 2026-12-19; no scroll-position getter |
| `ui.selectedChannel` | `h_ui_selected_channel` | `register`, `ui_selected_channel` | Live selected channel and routing readback, 2026-12-18 |
| `ui.showPicker` | `h_ui_show_picker` | `register`, `ui_show_picker` | Live: the plugin picker opened, operator-confirmed and closed with Escape; no API close exists, 2026-12-19 |
| `ui.showWindow` | `h_ui_show_window` | `register`, `ui_show_window` | Live selection/window used in native channel reorder and callback qualification, 2026-12-18 |
| `ui.snapMode` | `h_ui_snap_mode` | `register`, `ui_snap_mode` | Live read-only snap mode; positive setter still conditional, 2026-12-18 |

## MIDI callback entry points

Callbacks are events invoked by FL, not user operations. Implemented controller callbacks: `OnDeInit`, `OnIdle`, `OnInit`, `OnMidiMsg`, `OnProjectLoad`.

Other callbacks listed by the official manual: OnMidiIn, OnSysEx, OnNoteOn, OnNoteOff, OnControlChange, OnProgramChange, OnPitchBend, OnKeyPressure, OnChannelPressure, OnMidiOutMsg, OnRefresh, OnDoFullRefresh, OnUpdateBeatIndicator, OnDisplayZone, OnUpdateLiveMode, OnDirtyMixerTrack, OnDirtyChannel, OnFirstConnect, OnUpdateMeters, OnWaitingForInput, OnSendTempMsg. OnInitAll is noted in the 2026 API notes. Controller uses MIDI wake/idle and project generation tracking; no assumption idle or meter callbacks fire in every installed build.

## MIDI integer constants

Actual observed values, not executable operations.

| Name | Value |
| --- | ---: |
| `CC_ChanAfterTouch` | 253 |
| `CC_Free` | 384 |
| `CC_KeyAfterTouch` | 254 |
| `CC_Normal` | 0 |
| `CC_Note` | 256 |
| `CC_PLTrack` | 384 |
| `CC_PitchBend` | 255 |
| `CC_Special` | 128 |
| `CE_Delete` | 1 |
| `CE_New` | 0 |
| `CE_Rename` | 3 |
| `CE_Replace` | 2 |
| `CE_Select` | 4 |
| `CR_HighlightChannelMute` | 4 |
| `CR_HighlightChannelName` | 32 |
| `CR_HighlightChannelPanVol` | 8 |
| `CR_HighlightChannelSelect` | 64 |
| `CR_HighlightChannelTrack` | 16 |
| `CR_HighlightChannels` | 1 |
| `CR_ScrollToView` | 2 |
| `CT_AudioClip` | 4 |
| `CT_AutoClip` | 5 |
| `CT_GenPlug` | 2 |
| `CT_Hybrid` | 1 |
| `CT_Layer` | 3 |
| `CT_Sampler` | 0 |
| `CT_TS404` | 1 |
| `DotNote_Default` | 60 |
| `DotPan_Default` | 64 |
| `DotVol_Default` | 100 |
| `DotVol_Max` | 128 |
| `EETool_Brush` | 1 |
| `EETool_Cut` | 6 |
| `EETool_Del` | 2 |
| `EETool_IP` | 3 |
| `EETool_Mute` | 9 |
| `EETool_Pencil` | 0 |
| `EETool_Play` | 7 |
| `EETool_Sel` | 4 |
| `EETool_Slip` | 8 |
| `EETool_Step` | 10 |
| `EETool_Zoom` | 5 |
| `EE_EE` | 0 |
| `EE_PL` | 2 |
| `EE_PR` | 1 |
| `Event_CantInterpolate` | 0 |
| `Event_Centered` | 4 |
| `Event_Float` | 2 |
| `FFNEP_DontPromptName` | 2 |
| `FFNEP_FindFirst` | 0 |
| `FPN_OutCtrl` | 7 |
| `FPN_OutVoice` | 9 |
| `FPN_Param` | 0 |
| `FPN_ParamValue` | 1 |
| `FPN_Patch` | 3 |
| `FPN_Preset` | 6 |
| `FPN_Semitone` | 2 |
| `FPN_VoiceColor` | 8 |
| `FPN_VoiceLevel` | 4 |
| `FPN_VoiceLevelHint` | 5 |
| `FPT_AddAltMarker` | 34 |
| `FPT_AddMarker` | 33 |
| `FPT_ArrangementJog` | 123 |
| `FPT_ChannelJog` | 102 |
| `FPT_Copy` | 51 |
| `FPT_CountDown` | 115 |
| `FPT_Cut` | 50 |
| `FPT_Delete` | 54 |
| `FPT_Down` | 41 |
| `FPT_Enter` | 80 |
| `FPT_Escape` | 81 |
| `FPT_F1` | 60 |
| `FPT_F10` | 69 |
| `FPT_F11` | 70 |
| `FPT_F12` | 71 |
| `FPT_F2` | 61 |
| `FPT_F3` | 62 |
| `FPT_F4` | 63 |
| `FPT_F5` | 64 |
| `FPT_F6` | 65 |
| `FPT_F7` | 66 |
| `FPT_F8` | 67 |
| `FPT_F9` | 68 |
| `FPT_FastForward` | 14 |
| `FPT_HZoomJog` | 44 |
| `FPT_Insert` | 53 |
| `FPT_ItemMenu` | 91 |
| `FPT_Jog` | 0 |
| `FPT_Jog2` | 1 |
| `FPT_Left` | 42 |
| `FPT_Loop` | 15 |
| `FPT_LoopRecord` | 113 |
| `FPT_MarkerJumpJog` | 35 |
| `FPT_MarkerSelJog` | 36 |
| `FPT_Menu` | 90 |
| `FPT_Metronome` | 110 |
| `FPT_MixerWindowJog` | 121 |
| `FPT_Mode` | 17 |
| `FPT_MoveJog` | 8 |
| `FPT_Mute` | 16 |
| `FPT_Next` | 6 |
| `FPT_NextMixerWindow` | 120 |
| `FPT_NextWindow` | 58 |
| `FPT_No` | 83 |
| `FPT_NudgeMinus` | 107 |
| `FPT_NudgePlus` | 108 |
| `FPT_Overdub` | 112 |
| `FPT_Paste` | 52 |
| `FPT_PatternJog` | 100 |
| `FPT_Play` | 10 |
| `FPT_Previous` | 5 |
| `FPT_PreviousNext` | 7 |
| `FPT_Punch` | 30 |
| `FPT_PunchIn` | 31 |
| `FPT_PunchOut` | 32 |
| `FPT_Record` | 12 |
| `FPT_Rewind` | 13 |
| `FPT_Right` | 43 |
| `FPT_Save` | 92 |
| `FPT_SaveNew` | 93 |
| `FPT_ShuffleJog` | 122 |
| `FPT_Snap` | 48 |
| `FPT_SnapMode` | 49 |
| `FPT_StepEdit` | 114 |
| `FPT_Stop` | 11 |
| `FPT_Strip` | 2 |
| `FPT_StripHold` | 4 |
| `FPT_StripJog` | 3 |
| `FPT_TapTempo` | 106 |
| `FPT_TempoJog` | 105 |
| `FPT_TrackJog` | 101 |
| `FPT_Undo` | 20 |
| `FPT_UndoJog` | 22 |
| `FPT_UndoUp` | 21 |
| `FPT_Up` | 40 |
| `FPT_VZoomJog` | 45 |
| `FPT_WaitForInput` | 111 |
| `FPT_WindowJog` | 59 |
| `FPT_Yes` | 82 |
| `FineTune_Default` | 0 |
| `FromMIDI_Half` | 536870912 |
| `FromMIDI_Max` | 1073741824 |
| `GC_BackgroundColor` | 0 |
| `GC_Semitone` | 1 |
| `GPN_GetCurrentPreset` | -1 |
| `GT_All` | 15 |
| `GT_Cannot` | -1 |
| `GT_Form` | 2 |
| `GT_Global` | 8 |
| `GT_Menu` | 4 |
| `GT_None` | 0 |
| `GT_Plugin` | 1 |
| `HARMONICSCALE_AEOLIAN` | 20 |
| `HARMONICSCALE_ARABIC` | 11 |
| `HARMONICSCALE_BLUES` | 10 |
| `HARMONICSCALE_CHROMATIC` | 22 |
| `HARMONICSCALE_DIMINISHED` | 4 |
| `HARMONICSCALE_DOMINANTBEBOP` | 9 |
| `HARMONICSCALE_DORIAN` | 16 |
| `HARMONICSCALE_ENIGMATIC` | 12 |
| `HARMONICSCALE_HARMONICMINOR` | 1 |
| `HARMONICSCALE_HUNGARIANMINOR` | 15 |
| `HARMONICSCALE_JAPINSEN` | 7 |
| `HARMONICSCALE_LAST` | 22 |
| `HARMONICSCALE_LOCRIAN` | 21 |
| `HARMONICSCALE_LYDIAN` | 18 |
| `HARMONICSCALE_MAJOR` | 0 |
| `HARMONICSCALE_MAJORBEBOP` | 8 |
| `HARMONICSCALE_MAJORPENTATONIC` | 5 |
| `HARMONICSCALE_MELODICMINOR` | 2 |
| `HARMONICSCALE_MINORPENTATONIC` | 6 |
| `HARMONICSCALE_MIXOLYDIAN` | 19 |
| `HARMONICSCALE_NEAPOLITAN` | 13 |
| `HARMONICSCALE_NEAPOLITANMINOR` | 14 |
| `HARMONICSCALE_PHRYGIAN` | 17 |
| `HARMONICSCALE_WHOLETONE` | 3 |
| `HW_ChannelEvent` | 65536 |
| `HW_Dirty_ChannelRack` | 262144 |
| `HW_Dirty_ChannelRackGroup` | 32768 |
| `HW_Dirty_Colors` | 8192 |
| `HW_Dirty_ControlValues` | 4096 |
| `HW_Dirty_FocusedWindow` | 32 |
| `HW_Dirty_GraphEditor` | 524288 |
| `HW_Dirty_LEDs` | 256 |
| `HW_Dirty_Mixer_Controls` | 4 |
| `HW_Dirty_Mixer_Display` | 2 |
| `HW_Dirty_Mixer_Sel` | 1 |
| `HW_Dirty_Names` | 16384 |
| `HW_Dirty_Patterns` | 1024 |
| `HW_Dirty_Performance` | 64 |
| `HW_Dirty_RemoteLinkValues` | 512 |
| `HW_Dirty_RemoteLinks` | 16 |
| `HW_Dirty_Tracks` | 2048 |
| `HW_Dirty_Undo` | 131072 |
| `LB_Status_Default` | 0 |
| `LB_Status_Simple` | 1 |
| `LB_Status_Simplest` | 2 |
| `MIDI_ACTIVESENSING` | 254 |
| `MIDI_BEGINSYSEX` | 240 |
| `MIDI_CHANAFTERTOUCH` | 208 |
| `MIDI_CONTINUE` | 251 |
| `MIDI_CONTROLCHANGE` | 176 |
| `MIDI_ENDSYSEX` | 247 |
| `MIDI_KEYAFTERTOUCH` | 160 |
| `MIDI_MTCQUARTERFRAME` | 241 |
| `MIDI_NOTEOFF` | 128 |
| `MIDI_NOTEON` | 144 |
| `MIDI_PITCHBEND` | 224 |
| `MIDI_PROGRAMCHANGE` | 192 |
| `MIDI_SONGPOSPTR` | 242 |
| `MIDI_SONGSELECT` | 243 |
| `MIDI_START` | 250 |
| `MIDI_STOP` | 252 |
| `MIDI_SYSTEMMESSAGE` | 240 |
| `MIDI_SYSTEMRESET` | 255 |
| `MIDI_TIMINGCLOCK` | 248 |
| `MI_ScrollToView` | 2 |
| `MaxInt` | 2147483647 |
| `MiddleNote_Default` | 60 |
| `PAD_Color` | 2 |
| `PAD_Count` | 0 |
| `PAD_Empty` | 3 |
| `PAD_Muted` | 4 |
| `PAD_Semitone` | 1 |
| `PEAK_L` | 0 |
| `PEAK_LR` | 2 |
| `PEAK_LR_INV` | 3 |
| `PEAK_R` | 1 |
| `PIM_AlwaysPickup` | 1 |
| `PIM_FollowGlobal` | 2 |
| `PIM_None` | 0 |
| `PL_LoadError` | 101 |
| `PL_LoadOk` | 100 |
| `PL_Start` | 0 |
| `PME_FromHost` | 16 |
| `PME_FromMIDI` | 32 |
| `PME_FromScript` | 64 |
| `PME_LiveInput` | 1 |
| `PME_PreviewNote` | 8 |
| `PME_System` | 2 |
| `PME_System_Safe` | 4 |
| `PM_Playing` | 1 |
| `PM_Precount` | 2 |
| `PM_Stopped` | 0 |
| `REC_AnyInternalCtrl` | 10240 |
| `REC_Chan_AC_First` | 1536 |
| `REC_Chan_AC_Last` | 1791 |
| `REC_Chan_Arp_Chord` | 770 |
| `REC_Chan_Arp_First` | 768 |
| `REC_Chan_Arp_Gate` | 772 |
| `REC_Chan_Arp_Last` | 1023 |
| `REC_Chan_Arp_Repeat` | 773 |
| `REC_Chan_Arp_Time` | 771 |
| `REC_Chan_Clip` | 20480 |
| `REC_Chan_Crossfade` | 10 |
| `REC_Chan_Delay_First` | 512 |
| `REC_Chan_Delay_Last` | 767 |
| `REC_Chan_Delay_Time` | 516 |
| `REC_Chan_Env_First` | 4096 |
| `REC_Chan_Env_Hole` | 4109 |
| `REC_Chan_Env_LFOA` | 4107 |
| `REC_Chan_Env_LFO_First` | 4105 |
| `REC_Chan_Env_Last` | 6143 |
| `REC_Chan_Env_MA` | 4104 |
| `REC_Chan_Env_PLast` | 4112 |
| `REC_Chan_FCut` | 2 |
| `REC_Chan_FRes` | 3 |
| `REC_Chan_FType` | 5 |
| `REC_Chan_FXTrack` | 8 |
| `REC_Chan_First` | 0 |
| `REC_Chan_GateTime` | 9 |
| `REC_Chan_Last` | 268435455 |
| `REC_Chan_Misc` | 1024 |
| `REC_Chan_Mute` | 7 |
| `REC_Chan_NoteMask` | 4294967280 |
| `REC_Chan_NoteOff` | 16416 |
| `REC_Chan_NoteOn` | 16384 |
| `REC_Chan_NoteSlide` | 16392 |
| `REC_Chan_NoteSlideMask` | 8 |
| `REC_Chan_NoteSlideOfs` | 16393 |
| `REC_Chan_NoteSlideTo` | 16392 |
| `REC_Chan_Note_First` | 16384 |
| `REC_Chan_Note_Last` | 16416 |
| `REC_Chan_Note_Num` | 32 |
| `REC_Chan_OfsFCut` | 19 |
| `REC_Chan_OfsFRes` | 20 |
| `REC_Chan_OfsPan` | 16 |
| `REC_Chan_OfsPitch` | 18 |
| `REC_Chan_OfsVol` | 17 |
| `REC_Chan_Pan` | 1 |
| `REC_Chan_PianoRoll` | 16384 |
| `REC_Chan_Pitch` | 4 |
| `REC_Chan_Plugin_First` | 32768 |
| `REC_Chan_Plugin_Last` | 65535 |
| `REC_Chan_PortaTime` | 6 |
| `REC_Chan_SmpOfs` | 13 |
| `REC_Chan_StretchTime` | 14 |
| `REC_Chan_SwingMix` | 12 |
| `REC_Chan_TS404_Env_First` | 287 |
| `REC_Chan_TS404_Env_Last` | 291 |
| `REC_Chan_TS404_FCut` | 274 |
| `REC_Chan_TS404_FRes` | 275 |
| `REC_Chan_TS404_First` | 256 |
| `REC_Chan_TS404_Last` | 511 |
| `REC_Chan_TS404_Valid_First` | 259 |
| `REC_Chan_TS404_Valid_Last` | 293 |
| `REC_Chan_TimeOfs` | 11 |
| `REC_Chan_Track_First` | 1280 |
| `REC_Chan_Track_Last` | 1535 |
| `REC_Chan_Track_PLast` | 1282 |
| `REC_Chan_Vol` | 0 |
| `REC_Control` | 973 |
| `REC_Controller` | 981 |
| `REC_EnvRange` | 256 |
| `REC_FromInternalCtrl` | 2081 |
| `REC_FromMIDI` | 32 |
| `REC_FromMixThread` | 1 |
| `REC_GetValue` | 2 |
| `REC_GlobalChan` | 4095 |
| `REC_GlobalPlug` | 255 |
| `REC_GlobalPlugTrack` | 127 |
| `REC_Global_First` | 1073741824 |
| `REC_Global_Last` | 1073807360 |
| `REC_Init` | 512 |
| `REC_InitStore` | 576 |
| `REC_InternalCtrl` | 2048 |
| `REC_InvalidID` | 2147483647 |
| `REC_ItemMask` | 65535 |
| `REC_ItemRange` | 65536 |
| `REC_LastTweakedFirst` | -32 |
| `REC_LastTweakedLast` | -31 |
| `REC_MIDIController` | 1013 |
| `REC_MainFCut` | 1073741828 |
| `REC_MainFRes` | 1073741827 |
| `REC_MainPitch` | 1073741826 |
| `REC_MainShuffle` | 1073741825 |
| `REC_MainVol` | 1073741824 |
| `REC_MaxChan` | 4096 |
| `REC_MaxPat` | 4096 |
| `REC_MixerMask` | 4194303 |
| `REC_Mixer_EQ_First` | 1879056336 |
| `REC_Mixer_EQ_Freq` | 1879056344 |
| `REC_Mixer_EQ_Gain` | 1879056336 |
| `REC_Mixer_EQ_Last` | 1879056359 |
| `REC_Mixer_EQ_Q` | 1879056352 |
| `REC_Mixer_EQ_Type` | 1879056360 |
| `REC_Mixer_First` | 1879056192 |
| `REC_Mixer_Last` | 1879058239 |
| `REC_Mixer_Pan` | 1879056321 |
| `REC_Mixer_SS` | 1879056322 |
| `REC_Mixer_Send_First` | 1879056384 |
| `REC_Mixer_Send_Last` | 1879056895 |
| `REC_Mixer_Vol` | 1879056320 |
| `REC_NoLastTweaked` | 16384 |
| `REC_NoLink` | 1024 |
| `REC_NoSaveUndo` | 32768 |
| `REC_None` | 2147483647 |
| `REC_PLClip_First` | 0 |
| `REC_PLClip_Last` | 1610612735 |
| `REC_PLTrack_First` | 1610612736 |
| `REC_PLTrack_Last` | 1879048191 |
| `REC_Pat_Block` | 1610612736 |
| `REC_Pat_Clip` | 1342197760 |
| `REC_Pat_First` | 1342177280 |
| `REC_Pat_Last` | 1610612735 |
| `REC_Playlist` | 1342177280 |
| `REC_Playlist_First` | 1342177280 |
| `REC_Playlist_Last` | 1879048191 |
| `REC_Playlist_Old` | 1342177280 |
| `REC_PlugCallback` | 960 |
| `REC_PlugReserved` | 4096 |
| `REC_Plug_First` | 1879048192 |
| `REC_Plug_General_First` | 1879056128 |
| `REC_Plug_General_Last` | 1879056191 |
| `REC_Plug_Last` | 4026531839 |
| `REC_Plug_MixLevel` | 1879056129 |
| `REC_Plug_Mute` | 1879056128 |
| `REC_Plug_Plugin_First` | 1879080960 |
| `REC_Plug_Plugin_Last` | 1879113727 |
| `REC_PluginBase` | 32768 |
| `REC_PluginRange` | 32768 |
| `REC_Proj_First` | -257 |
| `REC_Reserved` | 2147483648 |
| `REC_SetAll` | 977 |
| `REC_SetChanged` | 128 |
| `REC_SetTouched` | 256 |
| `REC_ShowHint` | 4 |
| `REC_Smoothed` | 8192 |
| `REC_SomeGeneric` | 2147483646 |
| `REC_SongLength` | -3 |
| `REC_SongPosition` | -2 |
| `REC_Special` | -1 |
| `REC_StartStop` | -1 |
| `REC_Store` | 64 |
| `REC_TS404Delay_Feed` | 1073742080 |
| `REC_TS404Delay_First` | 1073742080 |
| `REC_TS404Delay_Pan` | 1073742081 |
| `REC_TS404Delay_Time` | 1073742083 |
| `REC_TS404Delay_Vol` | 1073742082 |
| `REC_Tempo` | 1073741829 |
| `REC_TrackRange` | 16 |
| `REC_UpdateControl` | 16 |
| `REC_UpdatePlugLabel` | 8 |
| `REC_UpdateValue` | 1 |
| `REC_Visual` | 26 |
| `REC_WrapperAfterTouch` | 268406912 |
| `REC_WrapperModWheel` | 268406785 |
| `ROUTE_StartingFromThis` | 1 |
| `ROUTE_ToThis` | 0 |
| `SBN_AIFF` | 21 |
| `SBN_BMP` | 23 |
| `SBN_DOWNLOAD` | 34 |
| `SBN_DS` | 5 |
| `SBN_DWP` | 18 |
| `SBN_FLAC` | 15 |
| `SBN_FLEXPack` | 28 |
| `SBN_FLM` | 3 |
| `SBN_FLP` | 1 |
| `SBN_FNV` | 19 |
| `SBN_FPR` | 9 |
| `SBN_FSC` | 10 |
| `SBN_FST` | 4 |
| `SBN_FXB` | 20 |
| `SBN_INSTR` | 36 |
| `SBN_LIB` | 31 |
| `SBN_LIBOWNED` | 32 |
| `SBN_M4A` | 35 |
| `SBN_MID` | 27 |
| `SBN_MP3` | 13 |
| `SBN_NEWS` | 29 |
| `SBN_NOTIFICATION` | 33 |
| `SBN_OGG` | 14 |
| `SBN_OSM` | 16 |
| `SBN_RBS` | 26 |
| `SBN_REDIRECT` | 37 |
| `SBN_REX` | 17 |
| `SBN_SF2` | 11 |
| `SBN_SHOP` | 30 |
| `SBN_SS` | 6 |
| `SBN_Speech` | 12 |
| `SBN_TS` | 25 |
| `SBN_TXT` | 22 |
| `SBN_WAV` | 7 |
| `SBN_WV` | 24 |
| `SBN_XI` | 8 |
| `SBN_ZIP` | 2 |
| `SM_Pat` | 0 |
| `SM_Song` | 1 |
| `SONGLENGTH_ABSTICKS` | 2 |
| `SONGLENGTH_BARS` | 3 |
| `SONGLENGTH_MS` | 0 |
| `SONGLENGTH_S` | 1 |
| `SONGLENGTH_STEPS` | 4 |
| `SONGLENGTH_TICKS` | 5 |
| `SS_Start` | 2 |
| `SS_StartStep` | 1 |
| `SS_Stop` | 0 |
| `ST_Beat` | 1 |
| `ST_Int` | 0 |
| `ST_PGB` | 2 |
| `Snap_AltNone` | 512 |
| `Snap_Bar` | 14 |
| `Snap_Beat` | 13 |
| `Snap_Cell` | 1 |
| `Snap_Default` | -2 |
| `Snap_Events` | 16 |
| `Snap_FlagsMask` | 255 |
| `Snap_ForceCell` | 256 |
| `Snap_FourthBeat` | 10 |
| `Snap_FourthStep` | 5 |
| `Snap_HalfBeat` | 12 |
| `Snap_HalfStep` | 7 |
| `Snap_Line` | 0 |
| `Snap_Markers` | 17 |
| `Snap_None` | 3 |
| `Snap_SixthBeat` | 9 |
| `Snap_SixthStep` | 4 |
| `Snap_Step` | 8 |
| `Snap_ThirdBeat` | 11 |
| `Snap_ThirdStep` | 6 |
| `StartcurfxCancelSmoothing` | 2 |
| `TLC_ColumnMode` | 128 |
| `TLC_Fill` | 2 |
| `TLC_GlobalSnap` | 8 |
| `TLC_MuteOthers` | 1 |
| `TLC_NoHardwareUpdate` | 1073741824 |
| `TLC_NoPlayCheck` | 64 |
| `TLC_NoSnap` | 16 |
| `TLC_Queue` | 4 |
| `TLC_Release` | 32 |
| `TLC_SecondPass` | 2147483648 |
| `TLC_SubNum_ClipPos` | 65536 |
| `TLC_SubNum_GroupNum` | 131072 |
| `TLC_SubNum_Leave` | 262144 |
| `TLC_SubNum_Normal` | 0 |
| `TLC_SubNum_Read` | 196608 |
| `TLC_TrackSnap` | 0 |
| `TLC_TriggerCheckColumnMode` | 512 |
| `TLC_WeakColumnMode` | 256 |
| `TN_FirstIns` | 1 |
| `TN_LastIns` | 2 |
| `TN_Master` | 0 |
| `TN_Sel` | 3 |
| `TrackNum_Master` | 0 |
| `UF_AudioRec` | 256 |
| `UF_AutoClip` | 512 |
| `UF_EE` | 1 |
| `UF_EEPR` | 3 |
| `UF_Knob` | 32 |
| `UF_None` | 0 |
| `UF_PL` | 4 |
| `UF_PLMarker` | 2048 |
| `UF_PR` | 2 |
| `UF_PRMarker` | 1024 |
| `UF_Plugin` | 4096 |
| `UF_SS` | 2 |
| `UF_SSLooping` | 8192 |
| `VER_ArchAndBuild` | 6 |
| `VER_Build` | 3 |
| `VER_FullVersionAndEdition` | 5 |
| `VER_Major` | 0 |
| `VER_Minor` | 1 |
| `VER_Release` | 2 |
| `VER_VersionAndEdition` | 4 |
| `curfxMinimalLatencyUpdate` | 8 |
| `curfxNoDeselectAll` | 4 |
| `curfxScrollToMakeVisible` | 1 |
| `fxSoloGetValue` | 3 |
| `fxSoloModeIgnorePrevious` | 4 |
| `fxSoloModeWithDestTracks` | 2 |
| `fxSoloModeWithSourceTracks` | 1 |
| `fxSoloSetOff` | 0 |
| `fxSoloSetOn` | 1 |
| `fxSoloToggle` | 2 |
| `pFinePitch` | 3 |
| `pModX` | 5 |
| `pModY` | 6 |
| `pPan` | 4 |
| `pPitch` | 0 |
| `pRelease` | 2 |
| `pRepeat` | 8 |
| `pShift` | 7 |
| `pVelocity` | 1 |
| `ssLoopNextBar` | -3 |
| `ssLoopNextBeat` | -2 |
| `ssLoopNextStep` | -1 |
| `ssLoopOff` | 0 |
| `widBrowser` | 4 |
| `widChannelRack` | 1 |
| `widMixer` | 0 |
| `widPianoRoll` | 3 |
| `widPlaylist` | 2 |
| `widPlugin` | 5 |
| `widPluginEffect` | 6 |
| `widPluginGenerator` | 7 |
| `widPluginPicker` | 8 |

## Piano Roll (separate script context)

The installed factory reference is authoritative for the following documented member names, but this session has not introspected or executed each one in the separate score interpreter. See [FL API notes](FL_API_2026.md) for historical observations.

| Object | Documented members | Current bridge disposition |
| --- | --- | --- |
| Note | number, time, length, group, pan, velocity, release, color, fcut, fres, pitchofs, slide, porta, muted, selected, repeats, clone | Number/time/length and normalized fields mapped; selected exported; clone used in import rollback; group/repeats unqualified, not exposed by typed note-write schema. MIDI input range 0–127 (native documentation includes note 131; that is outside this MIDI contract). Live positive pitch, timing, velocity, pan, color, mute, slide and transpose cases passed; other fields remain conditional. |
| Marker | time, name, mode, tsnum, tsden | No typed Piano Roll marker editing; separate from arrangement markers. Online manual additionally lists scale_root/scale_helper; not present in installed reference. |
| Score | PPQ, tsnum, tsden, clear, clearNotes, clearMarkers, getTimelineSelection, setTimelineSelection, getDefaultNoteProperties, getNextFreeGroupIndex, noteCount, addNote, getNote, deleteNote, markerCount, addMarker, getMarker, deleteMarker, snap_root_note, snap_scale_helper | PPQ/meter, note enumeration and edit, timeline selection mapped. Clear uses per-note deletion (does not intentionally delete markers). Live note transforms and timeline range set/get passed at 96 PPQ, 4/4; alternate native PPQ/meter and marker/group/scale/default-property operations remain unqualified. |
| ScriptDialog | ScriptDialog, restoreFormValues, setText, addInput, addInputKnob, addInputKnobInt, addInputCombo, addInputCheckbox, addInputText, addInputSurface, getInputValue, setNormalizedValue, addGroup, endGroup, execute | Dialog UI construction, not a DAW editing RPC. |
| TUtils / Utils | ProgressMsg, ShowMessage, log | Script diagnostics/UI, not exposed as editing operations. |
| Script callbacks | createDialog, apply | Optional script UI lifecycle, not user-callable bridge operations. |

Known native gaps: full Playlist clip enumeration/placement/deletion, arrangement switching, arbitrary generator instantiation and arbitrary preset loading are not established by this native census; retain existing restrictions and defer structural workflows to separately authorized batches.

## Targeted official-manual discrepancy review

The Image-Line MIDI scripting manual documents pattern length as beats, whereas the earlier tested fixture required step semantics. Keep conversion explicitly qualified by native PPQ/meter and pattern length; do not generalize the tested 4/4 fixture. Mixer linking uses group-relative channel indices; the corrected bridge translates the global target through the current group and refuses a missing or ambiguous mapping. Mixer count includes Master and Current; track availability still requires native bounds. Selection APIs present in the installed census are not all described in the online manual. The separate installed score reference provides timeline accessors, integer note positions/lengths, clone, group and repeats; neither reference guarantees insertion order or a persistent note identity. Online marker scale properties and installed reference differences require separate qualification. Hardware/internal callback functions are not automatic agent actions. Project creation/opening, recording and structural edits require dedicated fixture and intent qualification.

Unmapped symbols and unqualified signatures remain explicitly pending/conditional; this checkpoint does not establish complete applicable native execution.

## Official manual function-name cross-check (2026-12-16 ICT)

Compared the command rows in all 11 module tables under Modules and functions in the [official MIDI scripting manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm) with the installed API 45 census above. Duplicate overload names count once. The remaining three installed modules have no equivalent function table in that section. Names only; neither presence nor absence in this comparison proves a signature or behavior. All installed-only items remain conditional or out of agent scope unless separately qualified; manual-only items are not callable in this census. This comparison does not audit every constant value, signature, callback or optional external reference.

| Module | Manual names | Shared | Manual-only | Installed-only |
| --- | ---: | ---: | --- | --- |
| arrangement | 9 | 9 | — | `selectionClear`, `selectionIsActive`, `selectionSet` |
| channels | 48 | 46 | `getShuffle`, `setShuffle` | `closeGraphEditor`, `fillEachNSteps`, `getSwing`, `processRECEvent`, `rerollLoopStarterSample`, `rerollLoopStarterSteps`, `setSwing`, `updateGraphEditor` |
| device | 31 | 31 | — | `flrMidiCC`, `flrMidiNote`, `getIdleElapsed`, `isMidiOutAssigned`, `releaseCC`, `sendMsgGeneric` |
| general | 28 | 28 | — | `processRECEvent`, `restoreUndo` |
| launchMapPages | 12 | 12 | — | — |
| midi | 0 | 0 | — | `EncodeRemoteControlID` |
| mixer | 73 | 73 | — | `getPluginMuteState`, `getSlotCount`, `setPluginMuteState` |
| patterns | 28 | 28 | — | `getChannelLoopStyle`, `setChannelLoop`, `setLoopStarterRootNote` |
| playlist | 37 | 37 | — | `getSongStartTickPos`, `liveBlockNumToTime`, `liveTimeToBlockNum`, `scrollTo`, `trackCount` |
| plugins | 13 | 13 | — | — |
| screen | 0 | 0 | — | `addMeter`, `addTextLine`, `animateText`, `blank`, `deInit`, `displayBar`, `displayText`, `displayTimedText`, `drawRect`, `drawText`, `eraseRect`, `fillRect`, `findTextLine`, `getScreenActiveCounter`, `hideMenu`, `init`, `isBlanked`, `isUnBlank`, `keepDisplayActive`, `menuItemClick`, `menuNext`, `menuPrev`, `menuShowing`, `removeTextLine`, `setScreenActiveCounter`, `setup`, `unBlank`, `update` |
| transport | 20 | 20 | — | — |
| ui | 69 | 69 | — | `closeAllMenu`, `navigateBrowserMenu`, `showNotification` |
| utils | 0 | 0 | — | `ColorToHex`, `ColorToRGB`, `DivModU`, `FadeColor`, `GetNoteName`, `HSVtoRGB`, `InterNoSwap`, `KnobAccelToRes2`, `LightenColor`, `Limited`, `OffsetRect`, `RGBToColor`, `RGBToHSV`, `RGBToHSVColor`, `RectOverlap`, `RectOverlapEqual`, `Sign`, `SignOf`, `SwapInt`, `TClipLauncherLastClip`, `TRect`, `VolTodB`, `Zeros`, `Zeros_Strict` |

Totals: 368 distinct module-qualified manual names, 366 shared, 2 manual-only, 86 installed-only. The name comparison is complete for the reviewed module tables, not a full API signature/semantic qualification.

## Alternate native checkpoint (2026-12-17 ICT)

The channel-specific event editor now references channels.getRecEventId and ui.openEventEditor in the repository controller. Native alternate 192 PPQ / 3/4 reads and targeted edits were exercised, including duplicate channel names, repeated editor toggles, routing and preservation across patterns. The last automated read timed out and was reconciled by visually verified menu activation. Project-load callbacks are not reliable in the observed API 45 lifecycle; project-bound remote access is restricted. Native pattern-length conversion at the alternate meter was attempted but the setter reported busy; the 12-step readback is not a successful mutation. Actual channel reorder, alternate denominators, native partial-write rollback and remaining applicable signatures/operations are pending.

### Targeted signature and semantic review

The official MIDI scripting manual documents the following; the installed API census establishes symbol presence only.

| API | Documented contract | Batch 04 disposition |
| --- | --- | --- |
| `OnProjectLoad(status)` | Load-start / success / error event, statuses 0 / 100 / 101 | Controller signature and values match; observed missed callbacks prevent verified binding. Do not infer a project identifier from generation equality. |
| `general.getProjectTitle()`, `ui.getProgTitle()` | Project title / program title | Mutable display metadata, not a stable native project identity. No independently authenticated project identifier established. |
| `general.safeToEdit()` | Returns 1 when native setters are safe | Source revision 2 checks this predicate before the pattern-length setter; native execution verified for tested lengths at 192 PPQ / 3/4, 7/2 and 7/8. A positive result would not guarantee a subsequent setter succeeds or permit replay after an exception. |
| `patterns.getPatternLength(index)`, `patterns.setPatternLength(index, length)` | Manual describes beats | Observed native lengths use sixteenth-note steps. Revision 2 tested 1 and 512 steps and alternate timebase conversions; original busy receipt separately abandoned without replay. |
| `general.getRecPPQ()`, `general.getRecPPB()`, `general.setNumerator(numerator)`, `general.setDenominator(denominator)` | Timebase and time-signature operations | Actual 96/192 PPQ and 4/4, 3/4, 7/2, 7/8 reads verified; 7/2 and 7/8 yield 2,688 and 672 PPB at 192 PPQ. Positive native meter setter remains unqualified. |
| `ui.openEventEditor(eventId, mode, newWindow=0)` | Opens the editor for the specified event; documented Piano Roll example uses channel record-event ID | Current channel-specific two-argument call exercised. Targeted PID-bound deferred read publication and repeated automatic menu completion passed in tested cases. Optional new-window behavior, independent score identity and remaining GUI races are conditional. |

Source: [Image-Line MIDI scripting manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm). No new native operations were exposed based solely on the manual.

## Native continuation (2026-12-18 ICT)

Actual alternate native timebases, channel reorder with duplicate names, exact score targeting, both partial-insertion rollback branches, and original fixture restoration passed on isolated copies. FLP event 18 encodes sixteenth-note steps per beat (tested 2 and 8), not the displayed denominator. The controller did not report a project-load event or generation change on a same-process new-project transition; project-bound remote access remains restricted. The operation table records 15 newly qualified reversible controls. Positive loaded-plugin, device, meter setter and other pending/conditional cases are still not certified; see [Batch 04](BATCH04.md).

## Callback concurrency and identity census (2026-12-18 ICT)

Fresh installed introspection reconfirmed 14 modules and 452 callable symbols. Project author/genre/title, UI program title, recording filenames and timebase are not authoritative project identifiers. The controller reports MIDI wakes but no idle or load callback in the observed generation. The documented MIDI callbacks and meter setters do not expose separate numerator/denominator readback; the [Piano Roll Scripting API](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm) provides read-only score meter values, not a stable score/target identifier. The host now rechecks ready-state identity, PID, exact selection and queue availability at publication and validates the same binding after callback. Representative two-process local read concurrency passed; arbitrary operator GUI races, positive live meter setter and project binding remain conditional. The 12 updated handler rows reflect only the stated case, not universal operation qualification.

## Revision 3 installation and fixture reverification (2026-12-19 ICT)

The revision 3 controller was installed over revision 2 with a verified recovery copy; the installed bytes match the qualified source SHA-256 `45493f0051a5dcf0101bfd103c8324ae213f50f51295d2dcf428909758760d32`. FL Studio retained the same process and project; the controller identity became `25356:1797615751067414300:427657156000000` and the heartbeat reports native validation revision 3. A native recording-options round trip set metronome and countdown together, repeated the identical request to an idempotent no-change result, restored both switches to false, and reconciled each receipt; the final acknowledged receipt is `1797615769551057100`. The protected production Piano Roll script hash `c6f71184a61665b68e31910b137b6746d0b2856b0a98f8fb9b086983a1d7e729` is unchanged.

A subsequent read-only harness (`evidence/batch04/native-rev3-continuation-20261219.py`) reverified the restored fixture under revision 3: 96 PPQ / 384 ticks per bar, 4/4, 126 BPM, song mode, stopped transport at position zero, one channel routed to mixer insert 1, two patterns with pattern 1 holding the exact historical 16-note score (independent score-script read matching the retained readback byte for byte) and pattern 2 empty, all five recording switches false, and selection restored to channel 0/pattern 1. The historical abandoned receipt remains untouched. The operation table records the revision 3 `transport.setRecordingOptions` qualification; at this checkpoint the pending/conditional prefix count was 38. Later sections below supersede this count.

## Reversible controls, meter setter, plugin fixtures and port A/B (2026-12-19 ICT)

On the retained revision 3 fixture, four qualification harnesses passed (`native-classb-controls-20261219`, `native-meter-setter-20261219`, `native-plugin-fixture-20261219`, `native-plugin-setparamvalue-20261219`):

- **Transport**: playback start/stop with fresh `isPlaying` readback and position restoration; tap tempo (four spaced pulses, 126→145/147, restored 126); jog acknowledged but fixture-bounded (the press moved to the empty one-bar song region end and clamped; the typed "16th-note steps" description did not match observed behavior). Mixer solo/arm with independent readback and global recording unchanged; mixer select acknowledged with an echoed selection because no independent active-track getter exists in the API 45 mapping.
- **Positive meter setter**: 4/4→3/4→4/4 with the safe recovery workflow required by the gate — the deliberately uncertain dispatch receipt was reconciled by inspected operator disposition (fresh idle transport), fresh quarters-per-bar and PPB reads, and an independent process-bound score-script numerator/denominator pair readback ([3,4] then [4,4]); the 16-note score multiset stayed unchanged throughout.
- **Loaded-plugin fixtures**: Fruity Delay 3 loaded into insert 2 slot 0 from the install-side factory preset (no unload action exists, so restoration is by project reload). Positive qualification for `plugins.isValid/name/paramCount/params/getParam/findParam/presetCount/setParam/setParamValue` (60% real-unit set verified true with readback and restoration; an out-of-range 120% target honestly left the value unchanged) and preset navigation (parameter snapshots changed; exact preset indexing remains unreadable). `plugins.setPreset` and `plugins.showEditor` stay unqualified.
- **Findings**: (1) the typed `mixer_load_effect` resolver staged cross-drive presets into the user temp folder, which can never work when FL installs on another drive than `%TEMP%`, and its zero-action refusal recorded a blocking unknown receipt (operator-acknowledged after inspection); fixed in source with a same-name factory retry on FL's drive and FL-drive staging, plus regression tests. (2) `channels.isChannelSolo` reports true on this single-channel fixture before and after solo/unsolo requests and after a pristine fixture reload, so channels.solo is bounded on this fixture. (3) An unspaced tap-tempo burst had no observed effect; spaced pulses work.
- **Port −1 causal A/B**: the controlled restart harness (`restart-portab-20261219.py`) closed FL gracefully without saving (posted WM_CLOSE, then the N accelerator on the TMsgForm Confirm), set the saved fLMCP MIDI input registry Port from −1 to 0, relaunched the saved fixture, and observed the heartbeat for 100 seconds: idle calls stayed zero, falsifying the Port −1 hypothesis as the cause of missing OnIdle callbacks. Port was reverted to −1 with verified readback, and the pristine fixture was reloaded and fully reverified (16-note score exact, empty pattern 2, route 1, switches false, selection 0/1, empty FX slots) under the fresh controller identity `72492:1797620825847069300:432731859000000`.

The operation table records the newly qualified rows; at this checkpoint the pending/conditional prefix count was 24. Superseded by the final session below.

## Batch 04 closing session: identity closure, remaining rows and findings (2026-12-19 ICT, operator present)

The identity investigation closed with human-driven evidence: with the operator present, a deliberate File → New changed the loaded project completely (adversarial title cleared, channels 1→5, patterns 2→0) while the controller identity stayed unchanged, `last_project_load` stayed `null`, and idle calls stayed zero (`identity-transition-baseline-20261219.json`, `native-identity-operator-transition-20261219.jsonl`). The official manual documents no project identity API for controller scripts and no delivery conditions for `OnIdle`/`OnProjectLoad` beyond their one-line descriptions; the fail-closed binding gate therefore stays in force and project-bound remote access remains health-only.

Twenty-two further operation rows were qualified, bounded, or documented as unsupported with alternatives (`mixer.setSlot`, the undo family, `patterns.clone/duplicateData/clear/move`, `playlist.soloTrack/addMarker/selectTool`, `arrangement.jumpMarker`, `transport.setPlaybackSpeed`, `plugins.showEditor`, `channels.rerollLoopStarter`, the `ui.hint/hideWindow/scrollToChannel/browserNavigate/browserSelect/showPicker` family; `plugins.setPreset` is unsupported on API 45). A nine-step operator-confirmed visual batch and a 90-second adversarial session (operator interacting; three concurrent clients; 56/56 coordinated cycles, 249 interleaved reads) completed the applicable coverage. The pending/conditional prefix count is now 0. `plugins.fpcPads` was qualified on an operator-loaded FPC generator; `playlist.refresh` moved to a bounded live label (dispatch acknowledged in standard mode; the performance-mode live-clips effect stays conditional). `project.new`/`project.open` stay excluded behind the identity limitation. Known findings recorded with evidence: `patterns.clear` opens a modal Confirm on this build and starves the bridge heartbeat until answered; zero-action refusals record blocking unknown receipts (three instances reconciled after inspection; source classification fix pending installation); a misfiring score-read trigger activated a wrong factory script (busy state, dismissed, retriggered); `getUndoHistoryPos` does not move as its name suggests. Evidence-file honesty notes (last-writer-wins overwrites, FL autosave `_2`/`_3` fixture backups, the 137.0 tap-tempo figure) are recorded in `evidence/batch04/native-audit-corrections-20261219.jsonl`. See [Batch 04](BATCH04.md) for the disposition.
