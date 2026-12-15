( s -- s' )
(Takes a string "s" and removes all spaces before)
(the first non-space character, yielding "s'".   )
 
: sls
    dup strlen 0 = 
    if
        exit 
    then
    1 strcut
    swap
 
    dup " " stringcmp not 
    if
        pop 
        sls
    else  
        swap
        strcat 
        exit 
    then
;
