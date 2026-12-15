( s -- s' )
(Takes a string "s" and removes any spaces after)
(the last non-space character, yielding "s'".   )
: sts
    dup strlen 0 = 
    if
        exit 
    then
 
    dup strlen 1 - strcut
    dup
    " " stringcmp not 
    if
        pop 
        sts
    else 
        strcat 
        exit 
    then
;
