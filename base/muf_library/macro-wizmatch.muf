( wizmatch.MAC  --  3/9/93  by Squirrelly )
 
: wizmatch  ( s -- d )
    dup "#" 1 strncmp not if
        1 strcut swap pop atoi dbref
        exit
    then
    dup "*" 1 strncmp not if
        1 strcut swap pop .pmatch
        exit
    then
    dup "" strcmp not if pop "here" then
    match
;
