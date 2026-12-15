: def-pmatch (name -- dbref)
    dup "me" stringcmp not
    if
      pop "me" match exit
    then
    dup "#" 1 strncmp not
    if
      1 strcut swap pop
      dup number?
      if
        atoi dbref
        dup player? not if pop #-1 then
      else
        pop #-1
      then
    else
      "*" over strcat match
      dup not
      if
        pop 
        dup    
        if
          part_pmatch
        else
          pop #-1
        then
      else
        swap pop
      then
    then
    dup #-2 dbcmp
    if
        pop #-1
    then
;
