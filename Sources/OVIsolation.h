#import <Foundation/Foundation.h>

/// A test run (OV_DATA_DIR or OV_SNAPSHOT_DIR) must not touch the person's settings: everything written through
/// standardUserDefaults stays in memory and dies with the process, however it ends. Reading still sees the saved
/// settings and the launch arguments. Call first in main().
void OVIsolateDefaultsIfNeeded(void);
