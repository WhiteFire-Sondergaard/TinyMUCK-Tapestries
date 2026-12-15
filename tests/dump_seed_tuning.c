#include "../src/tune.c"

static void json_string(const char* value)
{
    putchar('"');
    for (const unsigned char* p = (const unsigned char*)value; *p; p++) {
        if (*p == '"' || *p == '\\') {
            putchar('\\');
        }
        if (*p < 32) {
            printf("\\u%04x", *p);
        } else {
            putchar(*p);
        }
    }
    putchar('"');
}

int main(int argc, char** argv)
{
    puts("{");
    for (struct tune_str_entry* entry = tune_str_list; entry->name; entry++) {
        printf("\"%s\":{\"type\":\"string\",\"value\":", entry->name);
        json_string(*entry->str);
        puts("},");
    }
    for (struct tune_time_entry* entry = tune_time_list; entry->name; entry++) {
        printf("\"%s\":{\"type\":\"duration\",\"value\":%d},\n", entry->name, *entry->tim);
    }
    for (struct tune_val_entry* entry = tune_val_list; entry->name; entry++) {
        printf("\"%s\":{\"type\":\"integer\",\"value\":%d},\n", entry->name, *entry->val);
    }
    for (struct tune_ref_entry* entry = tune_ref_list; entry->name; entry++) {
        printf("\"%s\":{\"type\":\"ref\",\"value\":{\"ref\":\"global\"}},\n", entry->name);
    }
    for (struct tune_bool_entry* entry = tune_bool_list; entry->name; entry++) {
        printf("\"%s\":{\"type\":\"boolean\",\"value\":%s}%s\n", entry->name,
            *entry->bool ? "true" : "false", (entry + 1)->name ? "," : "");
    }
    puts("}");
    return 0;
}
