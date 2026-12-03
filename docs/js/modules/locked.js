/* 10. Locked state (replaces "After-hours activity") — lock every object in view, then watch that nothing moves. */
SLockUI.make({
  id: 'locked', name: 'Locked state', icon: '🔒', alertNew: true, anon: true,
  desc: 'Locks every object it sees (what it is + where it is), including small things the detector does not name — those are labelled Obj 1, Obj 2, …. Every 10 s it compares the scene with the locked picture and alerts if anything MOVED, went MISSING, or if a NEW named object appeared. Nothing in the scene should move. People are not locked, but a person walking in counts as a new object.',
});
