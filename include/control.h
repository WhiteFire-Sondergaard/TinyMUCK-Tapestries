#ifndef MUCK_CONTROL_H
#define MUCK_CONTROL_H

#include <sys/select.h>

int control_open(void);
void control_select(fd_set* input, int* maxfd, struct timeval* timeout);
void local_control_dispatch(fd_set* input);
int control_shutdown_result(int saved);
void control_close(void);
int dump_database_checked(void);
int backup_database_checked(const char* directory);
int backup_stage_files(const char* directory, const char* database, const char* input);
int tune_save_parmsfile_checked(void);
int sync_parent_directory(const char* path);

#endif
