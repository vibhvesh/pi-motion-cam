/* Farm monitor · Equipment watch — lock where tractors / vehicles / equipment are parked, alert if one moves or goes missing. */
SLockUI.make({
  id: 'equipment', name: 'Equipment watch', icon: '🚜', alertNew: false, classes: ['truck', 'car', 'bus', 'motorcycle', 'bicycle'],
  desc: 'Locks the position of tractors, vehicles and equipment (the detector calls most tractors "truck" or "car") and alerts if one is moved or goes missing. New things appearing are ignored.',
  defaults: { classes: ['truck', 'car', 'bus', 'motorcycle', 'bicycle'] },
  fields: [{ k: 'classes', label: 'Watch these', type: 'classes', options: ['truck', 'car', 'bus', 'motorcycle', 'bicycle', 'chair', 'bench', 'suitcase', 'backpack'] }],
});
