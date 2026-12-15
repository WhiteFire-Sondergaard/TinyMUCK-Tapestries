: def-envprop
over ok? not if 
    pop pop "" exit then
over over getpropstr
dup if
    swap pop swap pop exit then
pop
swap location swap def-envprop
;
